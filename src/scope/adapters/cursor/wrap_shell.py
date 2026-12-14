"""Opt-in shell wrap (D017/D023): require `scope run` — Cursor ignores updatedCommand."""

from __future__ import annotations

import os
import re
import shlex
import sys
from pathlib import Path

WRAP_MARKER = "SCOPE_WRAP=1"

# D023 — hosts known not to honor beforeShellExecution updatedCommand.
CURSOR_UPDATEDCOMMAND_BROKEN: dict[str, str] = {
    "3.30.14": (
        "2026-12-01 Beqa Mac: Agents Window ignored updatedCommand; "
        "parent was Cursor Helper (Plugin) extension-host; no os_run; "
        "~/scope-canary.txt written outside workspace"
    ),
}

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][\w]*=")


def wrap_enabled_from_env() -> bool:
    return os.environ.get("SCOPE_WRAP", "").strip() in {"1", "true", "yes"}


def updated_command_host_status(cursor_version: str | None = None) -> tuple[str, str]:
    """Return (label_hint, detail) for Cursor updatedCommand support.

    label_hint is 'failed' for known-broken versions, else 'unsupported' until proven.
    """
    ver = (cursor_version or os.environ.get("SCOPE_CURSOR_VERSION") or "3.30.14").strip()
    if ver in CURSOR_UPDATEDCOMMAND_BROKEN:
        return (
            "failed",
            f"D023: Cursor {ver} does not honor beforeShellExecution updatedCommand "
            f"({CURSOR_UPDATEDCOMMAND_BROKEN[ver]})",
        )
    return (
        "unsupported",
        f"D023: Cursor updatedCommand not proven on version {ver!r}; "
        "wrap mode uses deny-until-scope-run",
    )


def is_ephemeral_interpreter(path: Path | str) -> bool:
    """True for temp dirs or brew Cellar versioned paths (break on brew upgrade)."""
    text = str(Path(path).expanduser()).replace("\\", "/").lower()
    needles = (
        "/var/folders/",
        "/tmp/",
        "/temp/",
        "/temporaryitems/",
        "/pytest-",
        "scope-scenario-home",
        "/xpg/",
        "/cellar/",
    )
    return any(n in text for n in needles)


def normalize_workspace_path(path: Path | str) -> Path:
    """realpath-equivalent: expand ~, resolve /var→/private/var, drop trailing slash."""
    return Path(path).expanduser().resolve()


def resolve_stable_python(*, preferred: str | None = None) -> Path:
    """Stable path for non-hook uses; prefer brew/usr bin, never Cellar."""
    from scope.adapters.cursor.runtime import resolve_venv_base_python

    if preferred:
        p = Path(preferred)
        if p.is_file() and not is_ephemeral_interpreter(p):
            return p
    try:
        return resolve_venv_base_python()
    except Exception:  # noqa: BLE001
        return Path(sys.executable)


def resolve_scope_entrypoint(*, home: Path | None = None) -> Path:
    """CLI the wrap hint must invoke — runtime install, not brew python -m scope."""
    from scope.config.paths import scope_paths

    paths = scope_paths(home=home) if home is not None else scope_paths()
    shim = paths.scope_home / "bin" / "scope"
    runtime_scope = paths.scope_home / "runtime" / "bin" / "scope"
    for cand in (shim, runtime_scope):
        if cand.is_file() or cand.is_symlink():
            return cand
    # Before setup finishes: still prefer the stable runtime path we will create.
    return runtime_scope


def ensure_scope_shim(paths) -> Path:
    """Install ~/.scope/bin/scope → durable scope entrypoint for wrap hints."""
    import sys

    from scope.adapters.cursor.runtime import MODE_CLI_VENV, read_runtime_stamp

    runtime_scope = paths.scope_home / "runtime" / "bin" / "scope"
    stamp = read_runtime_stamp(paths) or {}
    target: Path | None = None
    if str(stamp.get("mode") or "") == MODE_CLI_VENV:
        # Same tool venv as the invoking CLI (uv/pipx).
        cand = Path(sys.executable).resolve().parent / "scope"
        if cand.is_file():
            target = cand
    if target is None and runtime_scope.is_file():
        target = runtime_scope

    bin_dir = paths.scope_home / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    shim = bin_dir / "scope"
    if shim.is_symlink() or shim.exists():
        try:
            shim.unlink()
        except OSError:
            pass
    if target is not None:
        try:
            shim.symlink_to(target)
        except OSError:
            shim.write_text(
                "#!/bin/sh\n"
                f'exec {shlex.quote(str(target))} "$@"\n',
                encoding="utf-8",
            )
            shim.chmod(0o755)
    return shim


def _payload_root_strings(payload: dict) -> list[str]:
    raw: list[str] = []
    # workspacePaths: Antigravity; workspaceFolders: occasional IDE variants.
    for key in (
        "workspace_roots",
        "workspaceRoots",
        "workspace_root",
        "workspaceRoot",
        "workspacePaths",
        "workspaceFolders",
    ):
        val = payload.get(key)
        if isinstance(val, list):
            raw.extend(str(x) for x in val if x)
        elif isinstance(val, str) and val.strip():
            raw.append(val)
    return raw


def _payload_cwd_string(payload: dict) -> str | None:
    for key in ("cwd", "CWD", "workingDirectory", "working_directory"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def collect_workspace_roots(
    *candidates: Path | str | None,
    payload: dict | None = None,
    home: Path | str | None = None,
    include_unsafe: bool = False,
) -> list[Path]:
    """Normalize candidate roots from payload.workspace_roots, then cwd, then extras.

    Never invents HOME as a root. Unsafe roots are dropped unless include_unsafe.
    """
    from scope.core.workspace_sanity import filter_safe_roots

    raw: list[Path | str] = []
    if payload:
        raw.extend(_payload_root_strings(payload))
        cwd = _payload_cwd_string(payload)
        if cwd:
            raw.append(cwd)
    for c in candidates:
        if c is not None and str(c).strip():
            raw.append(c)

    out: list[Path] = []
    seen: set[str] = set()
    for item in raw:
        try:
            norm = normalize_workspace_path(item)
        except OSError:
            continue
        key = str(norm)
        if key not in seen:
            seen.add(key)
            out.append(norm)
    if include_unsafe:
        return out
    return filter_safe_roots(out, home=home)


def select_hook_workspace(
    payload: dict | None,
    *,
    home: Path,
) -> tuple[Path | None, str]:
    """Pick workspace: payload workspace_roots first, then cwd; never HOME.

    Returns (path_or_None, source_tag). None means no safe workspace was found.
    When the payload explicitly includes roots/cwd and all are unsafe, do not
    "rescue" via SCOPE_WORKSPACE — that was the Agents Window HOME bug (D027).
    """
    from scope.core.workspace_sanity import is_unsafe_workspace

    payload = payload or {}
    root_keys = ("workspace_roots", "workspaceRoots", "workspace_root", "workspaceRoot")
    payload_has_roots = any(k in payload for k in root_keys)
    payload_cwd = _payload_cwd_string(payload)

    def _safe(raw: str | None) -> Path | None:
        if not raw or not str(raw).strip():
            return None
        try:
            cand = normalize_workspace_path(raw)
        except OSError:
            return None
        bad, _ = is_unsafe_workspace(cand, home=home)
        return None if bad else cand

    # 1) workspace_roots from Cursor payload (first safe entry).
    for raw in _payload_root_strings(payload):
        cand = _safe(raw)
        if cand is not None:
            return cand, "workspace_roots"

    # 2) cwd from payload.
    cand = _safe(payload_cwd)
    if cand is not None:
        return cand, "cwd"

    # Explicit Cursor fields present but all unsafe → stop (do not use env/HOME).
    if payload_has_roots or payload_cwd:
        return None, "none"

    # 3) Env / process cwd only when the payload omitted roots+cwd (CLI/tests).
    for env_key in ("SCOPE_WORKSPACE", "CURSOR_PROJECT_DIR"):
        cand = _safe(os.environ.get(env_key))
        if cand is not None:
            return cand, env_key
    cand = _safe(str(Path.cwd()))
    if cand is not None:
        return cand, "process_cwd"

    return None, "none"


def _token_is_scope_cli(token: str) -> bool:
    name = Path(token).name
    return name == "scope"


def _token_is_python(token: str) -> bool:
    name = Path(token).name.lower()
    return name == "python" or name.startswith("python3")


def _find_scope_run(tokens: list[str]) -> tuple[int, int] | None:
    """Return (start_index, run_index) for a scope-run invocation, else None."""
    i = 0
    while i < len(tokens) and _ENV_ASSIGN_RE.match(tokens[i]):
        i += 1
    # python -m scope run
    if (
        i + 3 < len(tokens)
        and _token_is_python(tokens[i])
        and tokens[i + 1] == "-m"
        and tokens[i + 2] == "scope"
        and tokens[i + 3] == "run"
    ):
        return i, i + 3
    # [path/]scope run
    if i + 1 < len(tokens) and _token_is_scope_cli(tokens[i]) and tokens[i + 1] == "run":
        return i, i + 1
    # Search deeper (e.g. env -i … scope run) — still require contiguous scope run.
    for j in range(i, len(tokens) - 1):
        if (
            j + 3 < len(tokens)
            and _token_is_python(tokens[j])
            and tokens[j + 1] == "-m"
            and tokens[j + 2] == "scope"
            and tokens[j + 3] == "run"
        ):
            return j, j + 3
        if _token_is_scope_cli(tokens[j]) and tokens[j + 1] == "run":
            return j, j + 1
    return None


def parse_scope_run(command: str) -> dict | None:
    """Parse a wrap candidate. None if not a scope-run form.

    Keys: workspace_raw, workspace, has_double_dash, tokens.
    """
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return None
    if not tokens:
        return None
    found = _find_scope_run(tokens)
    if found is None:
        return None
    _start, run_idx = found
    i = run_idx + 1
    workspace_raw: str | None = None
    has_double_dash = False
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--":
            has_double_dash = True
            break
        if tok in {"-w", "--workspace"}:
            if i + 1 >= len(tokens) or tokens[i + 1] == "--":
                return {
                    "workspace_raw": None,
                    "workspace": None,
                    "has_double_dash": False,
                    "tokens": tokens,
                }
            workspace_raw = tokens[i + 1]
            i += 2
            continue
        if tok.startswith("--workspace="):
            workspace_raw = tok.split("=", 1)[1]
            i += 1
            continue
        # Unknown option: consume a following non-option value when present.
        if tok.startswith("-") and tok != "-":
            i += 1
            if i < len(tokens) and not tokens[i].startswith("-"):
                i += 1
            continue
        # Positional before -- → not a canonical wrap form.
        break

    workspace: Path | None = None
    if workspace_raw is not None:
        try:
            workspace = normalize_workspace_path(workspace_raw)
        except OSError:
            workspace = Path(workspace_raw).expanduser()

    return {
        "workspace_raw": workspace_raw,
        "workspace": workspace,
        "has_double_dash": has_double_dash,
        "tokens": tokens,
    }


def extract_scope_run_workspace(command: str) -> Path | None:
    """If command invokes `scope run -w <path>`, return that path; else None."""
    parsed = parse_scope_run(command)
    if not parsed or not parsed.get("has_double_dash"):
        return None
    return parsed.get("workspace")


def is_properly_scoped(
    command: str,
    *,
    workspace: Path | None = None,
    roots: list[Path] | None = None,
    home: Path | None = None,
) -> bool:
    """True when command is `scope run -w <allowed-root> -- …` (canonical wrap)."""
    from scope.core.workspace_sanity import filter_safe_roots, is_unsafe_workspace

    parsed = parse_scope_run(command)
    if not parsed:
        return False
    if not parsed["has_double_dash"]:
        return False
    raw = parsed["workspace_raw"]
    scoped = parsed["workspace"]
    if scoped is None or raw is None:
        return False
    # Hard refuse: HOME / ~ / / / protected — never "properly scoped", even if listed in roots.
    bad, _ = is_unsafe_workspace(scoped, home=home)
    if bad:
        return False
    if str(raw).strip() in {"/", "~", "$HOME", "${HOME}"}:
        return False

    allowed = list(roots or [])
    if workspace is not None:
        try:
            allowed.append(normalize_workspace_path(workspace))
        except OSError:
            allowed.append(Path(workspace).expanduser())
    if not allowed:
        allowed = collect_workspace_roots(workspace, home=home)
    allowed = filter_safe_roots(allowed, home=home)

    allowed_norm: set[str] = set()
    for root in allowed:
        try:
            allowed_norm.add(str(normalize_workspace_path(root)))
        except OSError:
            continue
    return str(scoped) in allowed_norm


def build_scoped_command(
    command: str,
    *,
    workspace: Path,
    python: Path | None = None,
    scope_bin: Path | None = None,
    home: Path | None = None,
) -> str:
    """Build the exact wrapped command agents should re-run under scope run."""
    from scope.core.workspace_sanity import refuse_unsafe_workspace

    del python  # legacy kw; hints must use the runtime scope entrypoint (D026).
    refuse_unsafe_workspace(workspace, home=home)
    ws = shlex.quote(str(normalize_workspace_path(workspace)))
    inner = shlex.quote(command)
    entry = scope_bin or resolve_scope_entrypoint(home=home)
    scope = shlex.quote(str(entry))
    # Non-login bash: -lc sources ~/.profile (e.g. .cargo/env) → Seatbelt noise.
    # Inherit PATH from the caller via env passthrough in `scope run`.
    return f"{scope} run -w {ws} -- /bin/bash -c {inner}"


def require_scope_run_decision(
    command: str,
    *,
    workspace: Path | None,
    roots: list[Path] | None = None,
    python: Path | None = None,
    home: Path | None = None,
) -> dict[str, str] | None:
    """If wrap mode should deny this command, return a deny hook response; else None.

    Unsafe workspace → deny with NO hint (D027).
    """
    from scope.core.workspace_sanity import (
        is_unsafe_workspace,
        unsafe_workspace_hook_response,
    )

    del python
    home_path = Path(home) if home is not None else Path.home()

    # If the command already claims a -w, refuse unsafe targets with no hint.
    parsed = parse_scope_run(command)
    if parsed and parsed.get("has_double_dash") and parsed.get("workspace") is not None:
        bad, detail = is_unsafe_workspace(parsed["workspace"], home=home_path)
        if bad or str(parsed.get("workspace_raw") or "").strip() in {
            "/",
            "~",
            "$HOME",
            "${HOME}",
        }:
            return unsafe_workspace_hook_response(detail=detail or "unsafe -w")

    if workspace is None:
        return unsafe_workspace_hook_response(detail="no safe workspace_roots/cwd")

    bad, detail = is_unsafe_workspace(workspace, home=home_path)
    if bad:
        return unsafe_workspace_hook_response(detail=detail)

    allowed_roots = collect_workspace_roots(
        workspace, *(roots or ()), home=home_path
    )
    if is_properly_scoped(
        command, workspace=workspace, roots=allowed_roots, home=home_path
    ):
        return None
    try:
        wrapped = build_scoped_command(command, workspace=workspace, home=home_path)
    except ValueError as exc:
        return unsafe_workspace_hook_response(detail=str(exc))
    if command.strip() == wrapped.strip():
        return None
    from scope.core.workspace_sanity import adapter_product_label

    label = adapter_product_label(os.environ.get("SCOPE_ADAPTER"))
    if label == "Cursor":
        why = "Cursor ignores updatedCommand — D023"
    elif label:
        why = f"{label} wrap mode"
    else:
        why = "wrap mode"
    return {
        "permission": "deny",
        "rule_id": "shell.require_scope_run",
        "reason": "wrap mode requires scope run (D017/D023)",
        "user_message": (
            f"Scope: shell must run under `scope run` ({why}). "
            "Re-run the wrapped command."
        ),
        "agent_message": (
            "Scope wrap mode (require scope run): re-issue this exact command:\n"
            f"{wrapped}"
        ),
    }


def probe_wrap_rewriter(*, workspace: Path | None = None) -> tuple[bool, str]:
    """Probe: scoped command builder still emits scope run (deny-until-wrap helper)."""
    ws = workspace or Path.cwd()
    try:
        out = build_scoped_command("echo scope-wrap-probe", workspace=ws)
    except ValueError as exc:
        return False, f"unsafe workspace: {exc}"
    ok = (
        "scope run" in out
        and "scope-wrap-probe" in out
        and " -m scope " not in out
        and "/bin/bash -c " in out
        and "/bin/bash -lc " not in out
    )
    return ok, out[:200]
