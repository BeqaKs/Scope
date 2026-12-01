"""Dedicated ~/.scope/runtime venv for the Cursor hook (D026).

Never point hooks at a brew Cellar interpreter or PYTHONPATH into a source clone.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from scope.config.paths import ScopePaths


class RuntimeInstallError(RuntimeError):
    """Hook runtime could not be created or failed its live check."""


def runtime_dir(paths: ScopePaths) -> Path:
    return paths.scope_home / "runtime"


def runtime_python(paths: ScopePaths) -> Path:
    return runtime_dir(paths) / "bin" / "python"


def remove_runtime(paths: ScopePaths) -> None:
    root = runtime_dir(paths)
    if root.exists():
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
    text = str(path).replace("\\", "/")
    lowered = text.lower()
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
    """Stable *symlink* path for `python -m venv` — prefer brew/usr bin, never Cellar."""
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

    raise RuntimeInstallError(
        "No stable base Python found for ~/.scope/runtime "
        "(need /opt/homebrew/bin/python3, /usr/bin/python3, or similar — not Cellar/temp)"
    )


def _project_root_for_install() -> Path:
    """Locate a pyproject.toml to `pip install` (non-editable)."""
    import scope

    here = Path(scope.__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "src" / "scope").is_dir():
            return parent
        if (parent / "pyproject.toml").is_file() and (parent / "scope").is_dir():
            return parent
    raise RuntimeInstallError(
        "Cannot locate Scope project root (pyproject.toml) to install into ~/.scope/runtime"
    )


def _runtime_imports_ok(py: Path) -> bool:
    check = subprocess.run(
        [str(py), "-c", "import scope, pydantic, typer, yaml; print(scope.__version__)"],
        capture_output=True,
        text=True,
    )
    return check.returncode == 0


def _create_venv(base: Path, root: Path) -> None:
    """Create a venv; prefer uv (works without Debian ensurepip)."""
    root.parent.mkdir(parents=True, exist_ok=True)
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)
    errors: list[str] = []
    uv = shutil.which("uv")
    if uv:
        proc = subprocess.run(
            [uv, "venv", "--python", str(base), str(root)],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and (root / "bin" / "python").is_file():
            return
        errors.append(f"uv venv: {(proc.stderr or proc.stdout or '')[:300]}")
    proc = subprocess.run(
        [str(base), "-m", "venv", str(root)],
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0 and (root / "bin" / "python").is_file():
        return
    errors.append(f"python -m venv: {(proc.stderr or proc.stdout or '')[:300]}")
    raise RuntimeInstallError(
        f"Failed to create runtime venv with {base}: " + " | ".join(errors)
    )


def _pip_install(py: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Install into runtime via uv pip (preferred) or python -m pip."""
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


def ensure_runtime(paths: ScopePaths) -> Path:
    """Create/update ~/.scope/runtime and install Scope + deps. Returns runtime python."""
    paths.ensure()
    root = runtime_dir(paths)
    py = runtime_python(paths)
    base = resolve_venv_base_python()
    project = _project_root_for_install()
    marker = root / ".scope-src"
    src_s = str(project.resolve())

    if (
        py.is_file()
        and marker.is_file()
        and marker.read_text(encoding="utf-8").strip() == src_s
        and _runtime_imports_ok(py)
    ):
        return py

    if not py.is_file():
        _create_venv(base, root)
        py = runtime_python(paths)
        if not py.is_file():
            raise RuntimeInstallError(f"runtime python missing after venv create: {py}")

    # Non-editable install so the runtime does not depend on the source tree.
    proc = _pip_install(py, "--upgrade", "pip", "wheel")
    if proc.returncode != 0:
        # uv may not need pip/wheel bootstrap; continue to project install.
        pass

    proc = _pip_install(py, "--reinstall", str(project))
    if proc.returncode != 0:
        # Older uv / pip may want --force-reinstall
        proc = _pip_install(py, "--force-reinstall", str(project))
    if proc.returncode != 0:
        remove_runtime(paths)
        raise RuntimeInstallError(
            f"Failed to install Scope into runtime from {project}: "
            f"{(proc.stderr or proc.stdout or '')[:500]}"
        )

    marker.write_text(src_s + "\n", encoding="utf-8")
    if not _runtime_imports_ok(py):
        remove_runtime(paths)
        raise RuntimeInstallError("runtime import check failed after pip install (missing deps?)")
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
    if not runtime_python(paths).is_file():
        return False, "missing ~/.scope/runtime/bin/python", {}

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


def write_guard_launcher(
    paths: ScopePaths,
    *,
    profile_name: str,
    wrap_shell: bool,
) -> Path:
    """Write ~/.scope/hooks/run_cursor_guard exec'ing runtime python -m guard."""
    import shlex

    ensure_runtime(paths)
    from scope.adapters.cursor.wrap_shell import ensure_scope_shim

    ensure_scope_shim(paths)
    launcher = paths.hooks_dir / "run_cursor_guard"
    rt_py = runtime_python(paths)
    wrap_export = "export SCOPE_WRAP=1\n" if wrap_shell else ""
    script = (
        "#!/bin/sh\n"
        "# Scope Cursor hook — uses ~/.scope/runtime (not Cellar, not source PYTHONPATH).\n"
        f"export SCOPE_PROFILE={shlex.quote(profile_name)}\n"
        f"export SCOPE_HOME={shlex.quote(str(paths.scope_home))}\n"
        f"{wrap_export}"
        f"exec {shlex.quote(str(rt_py))} -m scope.adapters.cursor.guard \"$@\"\n"
    )
    launcher.write_text(script, encoding="utf-8")
    launcher.chmod(0o755)

    # Refuse bad content
    text = launcher.read_text(encoding="utf-8")
    if "PYTHONPATH=" in text or "/Cellar/" in text:
        raise RuntimeInstallError("launcher must not set PYTHONPATH or use Cellar paths")

    local_bin = paths.home / ".local" / "bin"
    try:
        local_bin.mkdir(parents=True, exist_ok=True)
        link = local_bin / "scope-cursor-guard"
        if link.is_symlink() or link.exists():
            try:
                link.unlink()
            except OSError:
                pass
        link.symlink_to(launcher)
    except OSError:
        pass
    return launcher
