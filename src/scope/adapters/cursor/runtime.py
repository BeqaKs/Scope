"""Dedicated hook Python for Cursor/Claude/Codex guards (D026 / D044).

Never point hooks at a brew Cellar interpreter or PYTHONPATH into a source clone.

- **Dev checkout** (source tree found): install a copy into ``~/.scope/runtime``
  and reuse when version + source hash + python match (prefer uv).
- **Installed CLI** (uv/pipx/wheel, no source tree): use the invoking tool
  venv's ``sys.executable`` directly (``mode=cli_venv``) so hooks cannot
  reuse a stale ``~/.scope/runtime`` copy of an older Scope (D044).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from scope.config.paths import ScopePaths
from scope.hardening.chmod_guard import ChmodRefusedError, safe_chmod

RUNTIME_STAMP_NAME = ".scope-runtime.json"
MODE_SOURCE = "source_runtime"
MODE_CLI_VENV = "cli_venv"

_BASE_PYTHON_HINT = (
    "No usable base Python for ~/.scope/runtime. Candidates were missing, not "
    "executable, or Cellar/temp paths. Install a stable interpreter "
    "(e.g. brew install python@3.13) or use /usr/bin/python3, then: "
    "scope doctor && scope init -y "
    "(do not chmod Homebrew Cellar binaries)."
)


class RuntimeInstallError(RuntimeError):
    """Hook runtime could not be created or failed its live check."""


def runtime_dir(paths: ScopePaths) -> Path:
    return paths.scope_home / "runtime"


def runtime_python(paths: ScopePaths) -> Path:
    return runtime_dir(paths) / "bin" / "python"


def runtime_stamp_path(paths: ScopePaths) -> Path:
    return runtime_dir(paths) / RUNTIME_STAMP_NAME


def cli_version() -> str:
    """Version of the invoking Scope Guard CLI (single source of truth)."""
    try:
        from importlib.metadata import version

        return version("scope-guard")
    except Exception:  # noqa: BLE001
        from scope import __version__

        return str(__version__)


def homebrew_opt_python(py: Path | str) -> Path | None:
    """Map Homebrew Cellar libexec python → stable ``$PREFIX/opt/<formula>/…``.

    Cellar paths break on ``brew upgrade``; ``opt/<formula>`` survives. Also
    honors ``HOMEBREW_PREFIX`` (Apple Silicon ``/opt/homebrew``, Intel
    ``/usr/local``).
    """
    text = str(py).replace("\\", "/")
    parts = text.split("/")
    try:
        cellar_i = next(i for i, part in enumerate(parts) if part.lower() == "cellar")
    except StopIteration:
        return None
    # …/Cellar/<formula>/<version>/libexec/...
    if cellar_i + 3 >= len(parts):
        return None
    formula = parts[cellar_i + 1]
    rest = parts[cellar_i + 3 :]
    if not rest or rest[0] != "libexec":
        return None
    prefixes: list[Path] = []
    hb = os.environ.get("HOMEBREW_PREFIX", "").strip()
    if hb:
        prefixes.append(Path(hb))
    prefix_from_path = Path("/".join(parts[:cellar_i])) if cellar_i > 0 else None
    if prefix_from_path is not None:
        prefixes.append(prefix_from_path)
    for base in ("/opt/homebrew", "/usr/local"):
        prefixes.append(Path(base))
    seen: set[str] = set()
    for prefix in prefixes:
        key = str(prefix)
        if key in seen:
            continue
        seen.add(key)
        candidate = prefix / "opt" / formula / Path(*rest)
        # Prefer the unreolved opt symlink path when the symlink exists.
        if candidate.exists() or candidate.is_symlink():
            return candidate
    return None


def cli_python() -> Path:
    """Interpreter for installed-dist hooks — prefer durable Homebrew opt path."""
    py = Path(sys.executable)
    return homebrew_opt_python(py) or py


def effective_hook_python(paths: ScopePaths) -> Path | None:
    """Python the hook launchers should exec (dedicated runtime or CLI venv)."""
    stamp = read_runtime_stamp(paths)
    if stamp and str(stamp.get("mode") or "") == MODE_CLI_VENV:
        raw = str(stamp.get("python_path") or "").strip()
        if raw:
            path = Path(raw)
            if path.is_file():
                return path
        return None
    py = runtime_python(paths)
    return py if py.is_file() else None


def runtime_cli_version_mismatch(paths: ScopePaths) -> str | None:
    """Human warning when stamp/runtime version ≠ invoking CLI version."""
    stamp = read_runtime_stamp(paths)
    if not stamp:
        return None
    stamped = str(stamp.get("scope_version") or "").strip()
    current = cli_version()
    if stamped and stamped != current:
        return (
            f"WARNING: hook runtime stamp is Scope {stamped} but this CLI is "
            f"{current}. Guards may miss severity/features. "
            f"Fix: scope setup --adapter all --rebuild-runtime   "
            f"(or: scope init -y --rebuild-runtime)"
        )
    # Dedicated runtime venv: also compare importable version inside it.
    if str(stamp.get("mode") or MODE_SOURCE) != MODE_CLI_VENV:
        py = runtime_python(paths)
        if py.is_file():
            ok, ver = _runtime_imports_ok(py)
            if ok and ver and ver != current:
                return (
                    f"WARNING: ~/.scope/runtime imports Scope {ver} but this CLI "
                    f"is {current}. Fix: scope setup --adapter all --rebuild-runtime"
                )
    return None


def remove_runtime(paths: ScopePaths) -> None:
    root = runtime_dir(paths)
    if root.is_symlink():
        try:
            root.unlink()
        except OSError:
            pass
    elif root.exists():
        shutil.rmtree(root, ignore_errors=True)
    shim_dir = paths.scope_home / "bin"
    shim = shim_dir / "scope"
    if shim.exists() or shim.is_symlink():
        try:
            shim.unlink()
        except OSError:
            pass
    if shim_dir.is_dir():
        try:
            next(shim_dir.iterdir())
        except StopIteration:
            try:
                shim_dir.rmdir()
            except OSError:
                pass


def is_cellar_or_ephemeral(path: Path | str) -> bool:
    """True for throwaway / versioned Cellar paths that must not be hooked.

    Homebrew ``…/opt/<formula>/…`` paths are durable (survive upgrades) and are
    accepted even when ``resolve()`` lands in Cellar.
    """
    text = str(path).replace("\\", "/")
    lowered = text.lower()
    # Stable brew opt prefixes (Apple Silicon + Intel).
    if re.search(r"/opt/[^/]+/", lowered) and "/cellar/" not in lowered:
        return False
    if "/usr/local/opt/" in lowered and "/cellar/" not in lowered:
        return False
    if "/cellar/" in lowered:
        return True
    needles = (
        "/var/folders/",
        "/tmp/",
        "/temp/",
        "/temporaryitems/",
        "/pytest-",
        "scope-scenario-home",
    )
    return any(n in lowered for n in needles)


def resolve_venv_base_python() -> Path:
    """Stable *symlink* path for `python -m venv` — prefer brew/usr bin, never Cellar.

    Skips candidates that are not executable (``os.access(..., X_OK)``) so a
    broken Cellar/shim fallback cannot raise an uncaught PermissionError later.
    """
    candidates: list[Path] = [
        Path("/opt/homebrew/bin/python3"),
        Path("/usr/local/bin/python3"),
        Path("/usr/bin/python3"),
        Path("/bin/python3"),
    ]
    which = shutil.which("python3")
    if which:
        candidates.append(Path(which))
    candidates.append(Path(sys.executable))

    for cand in candidates:
        if not cand.is_file():
            continue
        # Non-executable base → skip and try the next candidate.
        if not os.access(cand, os.X_OK):
            continue
        # Keep the path as given (do not resolve into Cellar).
        if is_cellar_or_ephemeral(cand):
            continue
        try:
            real = cand.resolve()
            # Reject bare Cellar paths; allow brew/usr bin shims that resolve into Cellar.
            if is_cellar_or_ephemeral(real) and "/bin/" not in str(cand).replace("\\", "/"):
                continue
        except OSError:
            pass
        return cand

    raise RuntimeInstallError(_BASE_PYTHON_HINT)


def _venv_create_failure(base: Path, detail: str) -> RuntimeInstallError:
    return RuntimeInstallError(
        f"Cannot create ~/.scope/runtime with base Python {base}: {detail}. "
        "The interpreter may be missing exec permission or broken. "
        "Fix: install/use a stable Python (brew install python@3.13 or "
        "/usr/bin/python3), then scope doctor && scope init -y --rebuild-runtime "
        "(do not chmod Homebrew Cellar binaries)."
    )


def _project_root_for_install() -> Path:
    """Locate a pyproject.toml to install from (non-editable)."""
    import scope

    here = Path(scope.__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "src" / "scope").is_dir():
            return parent
        if (parent / "pyproject.toml").is_file() and (parent / "scope").is_dir():
            return parent
    # Cwd fallback (running `scope setup` from a checkout via runtime shim).
    cwd = Path.cwd()
    if (cwd / "pyproject.toml").is_file() and (
        (cwd / "src" / "scope").is_dir() or (cwd / "scope").is_dir()
    ):
        return cwd
    raise RuntimeInstallError(
        "Cannot locate Scope project root (pyproject.toml) to install into ~/.scope/runtime"
    )


def _scope_version_from_project(project: Path) -> str:
    """Read version from ``pyproject.toml`` (single source of truth)."""
    try:
        import tomllib
    except ImportError:  # pragma: no cover
        import tomli as tomllib  # type: ignore
    data = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data.get("project", {}).get("version") or "0")


def compute_source_hash(project: Path) -> str:
    """Content hash of pyproject + every .py under the Scope package tree.

    Non-editable ~/.scope/runtime installs a copy of the package; hashing only
    __init__/version left guard/policy edits invisible and reused a stale runtime
    (D032). Any .py change must invalidate the stamp.
    """
    h = hashlib.sha256()
    files: list[Path] = []
    pyproject = project / "pyproject.toml"
    if pyproject.is_file():
        files.append(pyproject)
    lock = project / "uv.lock"
    if lock.is_file():
        files.append(lock)
    pkg_roots = []
    for cand in (project / "src" / "scope", project / "scope"):
        if cand.is_dir():
            pkg_roots.append(cand)
    for root in pkg_roots:
        files.extend(sorted(p for p in root.rglob("*.py") if p.is_file()))
    # De-dupe while preserving order (src/scope preferred over scope/).
    seen: set[str] = set()
    for path in files:
        try:
            rel = path.resolve().relative_to(project.resolve()).as_posix()
        except ValueError:
            rel = path.name
        if rel in seen:
            continue
        seen.add(rel)
        h.update(rel.encode())
        h.update(b"\0")
        try:
            h.update(path.read_bytes())
        except OSError:
            continue
        h.update(b"\0")
    return h.hexdigest()


def _python_version_string(py: Path) -> str:
    proc = subprocess.run(
        [str(py), "-c", "import sys; print(sys.version.split()[0])"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def _runtime_imports_ok(py: Path) -> tuple[bool, str]:
    check = subprocess.run(
        [
            str(py),
            "-c",
            "import scope, typer; print(scope.__version__)",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if check.returncode != 0:
        return False, (check.stderr or check.stdout or "")[:300]
    return True, (check.stdout or "").strip()


def read_runtime_stamp(paths: ScopePaths) -> dict | None:
    path = runtime_stamp_path(paths)
    if not path.is_file():
        # Migrate legacy .scope-src path marker → treat as miss (rebuild once).
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def write_runtime_stamp(paths: ScopePaths, stamp: dict) -> None:
    runtime_stamp_path(paths).write_text(
        json.dumps(stamp, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def expected_runtime_stamp(project: Path, *, python_version: str) -> dict:
    return {
        "mode": MODE_SOURCE,
        "scope_version": _scope_version_from_project(project),
        "source_hash": compute_source_hash(project),
        "python_version": python_version,
        "project_root": str(project.resolve()),
    }


def _same_python_path(left: str, right: str) -> bool:
    if left == right:
        return True
    try:
        return Path(left).resolve() == Path(right).resolve()
    except OSError:
        return False


def expected_cli_venv_stamp(*, python_version: str) -> dict:
    # Keep the tool-venv shim path (do not resolve into /usr/bin) so launchers
    # stay on the uv/pipx environment that has scope-guard installed.
    py = cli_python()
    ver = cli_version()
    return {
        "mode": MODE_CLI_VENV,
        "scope_version": ver,
        "source_hash": f"cli_venv:{ver}",
        "python_version": python_version,
        "python_path": str(py),
    }


def runtime_stamp_matches(
    existing: dict | None,
    expected: dict,
) -> bool:
    if not existing:
        return False
    if str(expected.get("mode") or MODE_SOURCE) == MODE_CLI_VENV:
        for key in ("mode", "scope_version", "python_version"):
            if str(existing.get(key) or "") != str(expected.get(key) or ""):
                return False
        return _same_python_path(
            str(existing.get("python_path") or ""),
            str(expected.get("python_path") or ""),
        )
    for key in ("scope_version", "source_hash", "python_version"):
        if str(existing.get(key) or "") != str(expected.get(key) or ""):
            return False
    return True


def _test_runtime_template() -> Path | None:
    raw = os.environ.get("SCOPE_TEST_RUNTIME_TEMPLATE", "").strip()
    if not raw:
        return None
    path = Path(raw)
    if (path / "bin" / "python").is_file():
        return path
    return None


def _link_or_copy_runtime(src: Path, dest: Path) -> None:
    """Materialize template into dest (copy). Avoid shared-symlink stamp races in tests."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink():
        dest.unlink()
    elif dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(src, dest, symlinks=True)


def _create_venv(base: Path, root: Path) -> None:
    """Create a venv; prefer uv (cached, works without Debian ensurepip).

    OSError/PermissionError from a non-executable base become RuntimeInstallError
    with doctor-style guidance (never a raw traceback to the CLI user).
    """
    root.parent.mkdir(parents=True, exist_ok=True)
    if root.is_symlink():
        root.unlink()
    elif root.exists():
        shutil.rmtree(root, ignore_errors=True)
    errors: list[str] = []
    try:
        uv = shutil.which("uv")
        if uv:
            try:
                proc = subprocess.run(
                    [uv, "venv", "--python", str(base), str(root)],
                    capture_output=True,
                    text=True,
                )
            except OSError as exc:
                errors.append(f"uv venv: {exc}")
            else:
                if proc.returncode == 0 and (root / "bin" / "python").is_file():
                    return
                errors.append(f"uv venv: {(proc.stderr or proc.stdout or '')[:300]}")
        try:
            proc = subprocess.run(
                [str(base), "-m", "venv", str(root)],
                capture_output=True,
                text=True,
            )
        except OSError as exc:
            # PermissionError is an OSError subclass (non-executable base).
            raise _venv_create_failure(base, str(exc)) from exc
        if proc.returncode == 0 and (root / "bin" / "python").is_file():
            return
        errors.append(f"python -m venv: {(proc.stderr or proc.stdout or '')[:300]}")
    except RuntimeInstallError:
        raise
    except OSError as exc:
        raise _venv_create_failure(base, str(exc)) from exc
    raise _venv_create_failure(base, " | ".join(errors) if errors else "unknown error")


def _pip_install(py: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Install into runtime via uv pip (preferred, wheel cache) or python -m pip."""
    uv = shutil.which("uv")
    if uv:
        return subprocess.run(
            [uv, "pip", "install", "--python", str(py), *args],
            capture_output=True,
            text=True,
        )
    return subprocess.run(
        [str(py), "-m", "pip", "install", *args],
        capture_output=True,
        text=True,
    )


def _ensure_cli_venv_hook_python(paths: ScopePaths, *, rebuild: bool) -> Path:
    """Installed dist (no source tree): point hooks at the CLI tool venv (D044)."""
    py = cli_python()  # rewrites Homebrew Cellar → opt when possible (D052)
    if is_cellar_or_ephemeral(py):
        raise RuntimeInstallError(
            f"Installed CLI interpreter is ephemeral/Cellar ({py}); "
            "cannot use it for durable hooks. On Homebrew, hooks must use "
            "$HOMEBREW_PREFIX/opt/scope-guard/libexec/bin/python; otherwise "
            "install via pipx/uv tool or run setup from a source checkout."
        )
    ok, imported = _runtime_imports_ok(py)
    if not ok:
        raise RuntimeInstallError(
            f"Invoking CLI python cannot import Scope: {imported}"
        )
    py_ver = _python_version_string(py)
    expected = expected_cli_venv_stamp(python_version=py_ver)
    # Prefer metadata CLI version; imported version must match for safety.
    if imported and imported != expected["scope_version"]:
        expected["scope_version"] = imported
        expected["source_hash"] = f"cli_venv:{imported}"

    stamp = None if rebuild else read_runtime_stamp(paths)
    if runtime_stamp_matches(stamp, expected):
        return py

    # Drop any stale dedicated ~/.scope/runtime copy (e.g. leftover 0.4.0).
    remove_runtime(paths)
    paths.ensure()
    runtime_dir(paths).mkdir(parents=True, exist_ok=True)
    write_runtime_stamp(paths, expected)
    return py


def ensure_runtime(paths: ScopePaths, *, rebuild: bool = False) -> Path:
    """Return the Python used by hook launchers; rebuild/reuse as needed."""
    paths.ensure()
    root = runtime_dir(paths)
    py = runtime_python(paths)
    t0 = time.monotonic()

    if rebuild:
        remove_runtime(paths)
        py = runtime_python(paths)

    project: Path | None
    try:
        project = _project_root_for_install()
    except RuntimeInstallError:
        project = None

    if project is None:
        return _ensure_cli_venv_hook_python(paths, rebuild=rebuild)

    stamp = read_runtime_stamp(paths)
    # Switching from an old cli_venv stamp back to a checkout: rebuild dedicated venv.
    if stamp and str(stamp.get("mode") or "") == MODE_CLI_VENV and not rebuild:
        remove_runtime(paths)
        py = runtime_python(paths)
        stamp = None

    if py.is_file() and not rebuild:
        ok, ver = _runtime_imports_ok(py)
        if ok:
            py_ver = _python_version_string(py)
            expected = expected_runtime_stamp(project, python_version=py_ver)
            # Also refuse reuse when stamp/runtime version ≠ this CLI (D044).
            current = cli_version()
            if (
                runtime_stamp_matches(stamp, expected)
                and str(stamp.get("scope_version") or "") == current
                and (not ver or ver == current)
            ):
                return py
        # Stale or broken runtime — replace (seed or full rebuild below).
        remove_runtime(paths)
        py = runtime_python(paths)

    # Seed from session test template (avoid per-test venv builds).
    template = _test_runtime_template()
    if not rebuild and template is not None and not py.is_file():
        _link_or_copy_runtime(template, root)
        py = runtime_python(paths)
        ok, ver = _runtime_imports_ok(py)
        py_ver = _python_version_string(py) if ok else ""
        expected = expected_runtime_stamp(project, python_version=py_ver)
        tpl_stamp: dict | None = None
        tpl_stamp_path = template / RUNTIME_STAMP_NAME
        if tpl_stamp_path.is_file():
            try:
                loaded = json.loads(tpl_stamp_path.read_text(encoding="utf-8"))
                tpl_stamp = loaded if isinstance(loaded, dict) else None
            except (OSError, json.JSONDecodeError):
                tpl_stamp = None
        current = cli_version()
        if (
            ok
            and runtime_stamp_matches(tpl_stamp, expected)
            and str((tpl_stamp or expected).get("scope_version") or "") == current
            and (not ver or ver == current)
        ):
            out = dict(tpl_stamp or expected)
            out.setdefault("mode", MODE_SOURCE)
            write_runtime_stamp(paths, out)
            return py
        # Template unusable — fall through to full rebuild.
        remove_runtime(paths)
        py = runtime_python(paths)

    base = resolve_venv_base_python()
    # Full rebuild on mismatch so we never mix partial installs.
    if root.exists() or root.is_symlink():
        remove_runtime(paths)
    _create_venv(base, root)
    py = runtime_python(paths)
    if not py.is_file():
        raise RuntimeInstallError(f"runtime python missing after venv create: {py}")

    # Fresh install (uv uses wheel cache; avoid --reinstall on first fill).
    proc = _pip_install(py, str(project))
    if proc.returncode != 0:
        remove_runtime(paths)
        raise RuntimeInstallError(
            f"Failed to install Scope into runtime from {project}: "
            f"{(proc.stderr or proc.stdout or '')[:500]}"
        )

    ok, ver = _runtime_imports_ok(py)
    if not ok:
        remove_runtime(paths)
        raise RuntimeInstallError(f"runtime import check failed after install: {ver}")

    py_ver = _python_version_string(py)
    stamp_out = expected_runtime_stamp(project, python_version=py_ver)
    stamp_out["built_s"] = round(time.monotonic() - t0, 3)
    write_runtime_stamp(paths, stamp_out)
    # Drop legacy marker if present.
    legacy = root / ".scope-src"
    if legacy.is_file():
        try:
            legacy.unlink()
        except OSError:
            pass
    return py


def probe_hook_live(
    paths: ScopePaths,
    *,
    workspace: Path,
    command: str = "echo hi",
    wrap_shell: bool | None = None,
) -> tuple[bool, str, dict]:
    """Run the launcher with a minimal env; require a real allow/deny (not fail-closed)."""
    launcher = paths.hooks_dir / "run_cursor_guard"
    if not launcher.is_file():
        return False, "missing run_cursor_guard launcher", {}
    if effective_hook_python(paths) is None:
        return False, "missing hook python (runtime or CLI venv)", {}

    state_wrap = False
    try:
        from scope.config.state import load_state

        st = load_state(paths)
        state_wrap = bool(st and st.wrap_shell_via_scope_run)
    except Exception:  # noqa: BLE001
        pass
    use_wrap = state_wrap if wrap_shell is None else wrap_shell

    payload = json.dumps(
        {
            "command": command,
            "hook_event_name": "beforeShellExecution",
            "workspace_roots": [str(workspace)],
            "cwd": str(workspace),
        }
    )
    env = {
        "HOME": str(paths.home),
        "PATH": "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
        "SCOPE_HOME": str(paths.scope_home),
        "SCOPE_WORKSPACE": str(workspace),
        "LANG": "C.UTF-8",
        # D045: doctor/init self-tests must not append deny noise to activity.jsonl.
        "SCOPE_PROBE": "1",
    }
    # Launcher already exports SCOPE_PROFILE / SCOPE_WRAP; don't rely on ambient venv.
    proc = subprocess.run(
        [str(launcher)],
        input=payload,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    raw = (proc.stdout or "").strip()
    try:
        result = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return False, f"non-JSON hook output: {raw[:200]!r}; stderr={(proc.stderr or '')[:200]}", {}

    if not isinstance(result, dict) or result.get("permission") not in {"allow", "deny"}:
        return False, f"invalid hook result: {result!r}", result if isinstance(result, dict) else {}

    msg = str(result.get("user_message") or "") + str(result.get("agent_message") or "")
    if "hook failed closed" in msg.lower() or "ModuleNotFoundError" in (proc.stderr or ""):
        return False, f"hook error path: {msg[:200]}; stderr={(proc.stderr or '')[:200]}", result

    # Sanity for wrap mode default probe
    if use_wrap and command == "echo hi" and result.get("permission") != "deny":
        return False, f"wrap mode expected deny for echo hi, got {result}", result

    return True, f"permission={result.get('permission')} rule={result.get('rule_id')}", result


def safe_hook_command(launcher: Path) -> str:
    """Absolute launcher path for agent hook configs — never a shell string with args.

    Hook inputs must not be interpolated into shell; the agent config command is
    solely this path (no metacharacters, no concatenation of untrusted text).
    """
    text = str(launcher.expanduser())
    # Refuse anything that would require shell evaluation.
    if any(ch in text for ch in ('"', "'", "`", "$", ";", "|", "&", "\n", "\r")):
        raise RuntimeInstallError(
            f"hook launcher path contains shell metacharacters: {text!r}"
        )
    return text


_CURSOR_ALLOW_JSON = (
    '{"permission":"allow","hookSpecificOutput":'
    '{"hookEventName":"PreToolUse","permissionDecision":"allow"}}'
)
_CLINE_ALLOW_JSON = '{"cancel": false}'


def _allow_echo(adapter_id: str) -> str:
    """Shell command printing the agent's allow answer (empty for passthrough agents)."""
    if adapter_id == "cursor":
        return f"echo '{_CURSOR_ALLOW_JSON}'\n"
    if adapter_id == "cline":
        return f"echo '{_CLINE_ALLOW_JSON}'\n"
    return ""


def write_module_launcher(
    paths: ScopePaths,
    *,
    launcher_name: str,
    module: str,
    profile_name: str,
    wrap_shell: bool,
    rebuild_runtime: bool = False,
    comment: str = "Scope hook",
    link_name: str | None = None,
    adapter_id: str | None = None,
) -> Path:
    """Write ~/.scope/hooks/<launcher> — resilient shim → hook_runner (D053).

    Missing/broken interpreter → allow + warn (never brick the agent). Live
    guard path goes through ``scope.adapters.hook_runner`` (timeout/crash policy).
    """
    import shlex

    rt_py = ensure_runtime(paths, rebuild=rebuild_runtime)
    from scope.adapters.cursor.wrap_shell import ensure_scope_shim

    ensure_scope_shim(paths)
    launcher = paths.hooks_dir / launcher_name
    stamp = read_runtime_stamp(paths) or {}
    mode = str(stamp.get("mode") or MODE_SOURCE)
    py_note = (
        "CLI tool venv (installed dist; D044)"
        if mode == MODE_CLI_VENV
        else "~/.scope/runtime (not Cellar, not source PYTHONPATH)"
    )
    wrap_export = "export SCOPE_WRAP=1\n" if wrap_shell else ""
    aid = adapter_id
    if not aid:
        if "claude_code" in module:
            aid = "claude_code"
        elif "codex" in module:
            aid = "codex"
        else:
            aid = "cursor"
    from scope.hardening.alerts import shell_raise_python_missing_snippet

    py_q = shlex.quote(str(rt_py))
    # D053: missing Python → ALLOW + loud alert (flag + high-severity activity).
    alert_snip = shell_raise_python_missing_snippet()
    warn_line = (
        "  echo \"Scope: Python missing — allowing this turn so your agent "
        "keeps working. Fix: scope doctor\" >&2\n"
    )
    allow_tail = "".join(f"  {line}\n" for line in (_allow_echo(aid) + "exit 0").splitlines())
    script = (
        "#!/bin/sh\n"
        f"# {comment} — uses {py_note}; resilient runner (D053).\n"
        f"# Target guard module (via hook_runner): {module}\n"
        f"export SCOPE_PROFILE={shlex.quote(profile_name)}\n"
        f"export SCOPE_HOME={shlex.quote(str(paths.scope_home))}\n"
        f"export SCOPE_ADAPTER={shlex.quote(aid)}\n"
        f"{wrap_export}"
        f"SCOPE_PY={py_q}\n"
        "if [ ! -x \"$SCOPE_PY\" ] && [ ! -f \"$SCOPE_PY\" ]; then\n"
        f"{warn_line}"
        f"{alert_snip}"
        f"{allow_tail}"
        "fi\n"
        f'exec "$SCOPE_PY" -m scope.adapters.hook_runner "$@"\n'
    )
    launcher.write_text(script, encoding="utf-8")
    try:
        # Match D051 stub mode (0755) so harden_scope_tree does not churn bits.
        safe_chmod(launcher, 0o755, paths=paths)
    except ChmodRefusedError as exc:
        raise RuntimeInstallError(str(exc)) from exc

    text = launcher.read_text(encoding="utf-8")
    if "PYTHONPATH=" in text or "/Cellar/" in text:
        raise RuntimeInstallError("launcher must not set PYTHONPATH or use Cellar paths")

    if link_name:
        local_bin = paths.home / ".local" / "bin"
        try:
            local_bin.mkdir(mode=0o700, parents=True, exist_ok=True)
            link = local_bin / link_name
            if link.is_symlink() or link.exists():
                try:
                    link.unlink()
                except OSError:
                    pass
            link.symlink_to(launcher)
        except OSError:
            pass
    return launcher


def write_guard_launcher(
    paths: ScopePaths,
    *,
    profile_name: str,
    wrap_shell: bool,
    rebuild_runtime: bool = False,
) -> Path:
    """Write ~/.scope/hooks/run_cursor_guard exec'ing runtime python -m guard.

    Overwrites any uninstall allow-only stub left at this path (D051).
    """
    return write_module_launcher(
        paths,
        launcher_name="run_cursor_guard",
        module="scope.adapters.cursor.guard",
        profile_name=profile_name,
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        comment="Scope Cursor hook",
        link_name="scope-cursor-guard",
    )


# --- uninstall allow-only stubs (D051) ---

# Cursor agent PreToolUse fail-closed + Cursor hooks.json before* events both
# accept an allow decision in this payload. Keep the script dependency-free.
ALLOW_ONLY_HOOK_STUB = """#!/bin/sh
# Scope uninstall stub — allow-only so Cursor does not fail closed after Scope is removed.
# Replaced by the real guard on the next `scope init` / `scope setup`.
echo '{"permission":"allow","hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"allow"}}'
exit 0
"""

CURSOR_LAUNCHER_NAMES = (
    "run_cursor_guard",
)

OTHER_ADAPTER_LAUNCHER_NAMES = frozenset(
    {
        "run_claude_guard",
        "run_codex_guard",
        "run_devin_guard",
        "run_cline_guard",
        "run_gemini_guard",
        "run_copilot_guard",
        "run_kiro_guard",
    }
)


def collect_registered_cursor_hook_paths(paths: ScopePaths) -> list[Path]:
    """Launchers Cursor may still invoke after uninstall (hooks.json + hooks dir)."""
    found: list[Path] = []
    seen: set[str] = set()

    def add(p: Path) -> None:
        key = str(p)
        if key in seen:
            return
        seen.add(key)
        found.append(p)

    hooks_dir = paths.hooks_dir
    for name in CURSOR_LAUNCHER_NAMES:
        add(hooks_dir / name)

    # Any existing Scope launchers already on disk under hooks/
    if hooks_dir.is_dir():
        for child in hooks_dir.iterdir():
            if (
                child.is_file()
                and child.name.startswith("run_")
                and "guard" in child.name
                and child.name not in OTHER_ADAPTER_LAUNCHER_NAMES
            ):
                add(child)

    # Commands referenced from ~/.cursor/hooks.json (absolute or bare launcher names)
    cursor_hooks = paths.home / ".cursor" / "hooks.json"
    if cursor_hooks.is_file():
        try:
            doc = json.loads(cursor_hooks.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            doc = None
        if isinstance(doc, dict):
            hooks = doc.get("hooks") or {}
            if isinstance(hooks, dict):
                for entries in hooks.values():
                    if not isinstance(entries, list):
                        continue
                    for entry in entries:
                        if not isinstance(entry, dict):
                            continue
                        command = str(entry.get("command") or "")
                        if "run_cursor_guard" not in command and "scope/hooks/" not in command.replace(
                            "\\", "/"
                        ):
                            continue
                        # First path-like token
                        for part in command.replace("'", " ").replace('"', " ").split():
                            if "run_cursor_guard" in part or "/.scope/hooks/" in part.replace("\\", "/"):
                                add(Path(part).expanduser())
                                break
    return found


def allow_only_stub_script(adapter_id: str) -> str:
    """Allow-only uninstall stub in the answer shape the agent expects."""
    if adapter_id == "cursor":
        return ALLOW_ONLY_HOOK_STUB
    return (
        "#!/bin/sh\n"
        "# Scope uninstall stub — allow-only so the agent does not fail closed after "
        "Scope is removed.\n"
        "# Replaced by the real guard on the next `scope init` / `scope setup`.\n"
        f"{_allow_echo(adapter_id)}"
        "exit 0\n"
    )


def write_allow_only_hook_stubs(
    launchers: list[Path], *, script: str = ALLOW_ONLY_HOOK_STUB
) -> list[Path]:
    """Write executable allow-only stubs at the given launcher paths.

    Always mode ``0755``. Never leave a non-executable stub behind — Cursor
    Settings may still point here after uninstall (D051); a 0644 stub fail-closes
    the IDE (exit 126).
    """
    written: list[Path] = []
    for path in launchers:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(script, encoding="utf-8")
            try:
                safe_chmod(path, 0o755)
            except ChmodRefusedError:
                # Out-of-bounds path: remove the partial write rather than brick Cursor.
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
                continue
            # Re-check: never leave a stub without owner +x.
            mode = path.stat().st_mode & 0o777
            if mode & 0o100 == 0:
                safe_chmod(path, 0o755)
            written.append(path)
        except OSError:
            continue
    return written
