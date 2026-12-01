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
    text = str(Path(path).expanduser()).replace("\\", "/").lower()
    needles = (
        "/var/folders/",
        "/tmp/",
        "/temp/",
        "/temporaryitems/",
        "/pytest-",
        "scope-scenario-home",
        "/xpg/",  # some CI scratch
    )
    return any(n in text for n in needles)


def resolve_stable_python(*, preferred: str | None = None) -> Path:
    """Pick a non-temp interpreter for hooks.json (packaging gap fix)."""
    candidates: list[Path] = []
    if preferred:
        candidates.append(Path(preferred))
    candidates.append(Path(sys.executable))
    for name in ("python3", "python"):
        import shutil

        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for p in (Path("/usr/bin/python3"), Path("/bin/python3")):
        candidates.append(p)

    for cand in candidates:
        try:
            resolved = cand.expanduser().resolve()
        except OSError:
            continue
        if resolved.is_file() and not is_ephemeral_interpreter(resolved):
            return resolved
    # Last resort — may still be ephemeral; doctor will flag it.
    return Path(sys.executable).resolve()


def scope_pythonpath() -> str:
    """Directory to put on PYTHONPATH so `import scope` works for the guard."""
    import scope

    # .../site-packages or .../src
    return str(Path(scope.__file__).resolve().parent.parent)


_SCOPE_RUN_RE = re.compile(
    r"(?i)(?:^|[\s;|&])(?:(?:[A-Za-z_][\w]*=\S+\s+)*)"
    r"(?:(?P<pre>(?:\S+[/\\])?(?:python3?|python)\s+-m\s+)|(?P<pre2>(?:\S+[/\\])?))"
    r"scope\s+run\b(?P<rest>.*)$"
)


def extract_scope_run_workspace(command: str) -> Path | None:
    """If command invokes `scope run -w <path>`, return that path; else None."""
    text = command.strip()
    # Fast reject
    if not re.search(r"(?i)\bscope\s+run\b", text):
        return None
    # Find -w / --workspace after scope run
    m = re.search(
        r"(?i)\bscope\s+run\b(?:\s+--?\w+(?:\s+\S+)?)*?\s+(?:-w|--workspace)(?:\s+|=)(\S+)",
        text,
    )
    if not m:
        # scope run without -w defaults to cwd — treat as missing explicit workspace (deny)
        return None
    raw = m.group(1).strip().strip("'\"")
    try:
        return Path(raw).expanduser().resolve()
    except OSError:
        return Path(raw).expanduser()


def is_properly_scoped(command: str, *, workspace: Path) -> bool:
    """True when command already runs under scope run -w <this workspace> -- …"""
    ws = workspace.expanduser().resolve()
    scoped_ws = extract_scope_run_workspace(command)
    if scoped_ws is None:
        return False
    try:
        return scoped_ws == ws
    except Exception:  # noqa: BLE001
        return False


def build_scoped_command(command: str, *, workspace: Path, python: Path | None = None) -> str:
    """Build the exact wrapped command agents should re-run under scope run."""
    ws = shlex.quote(str(workspace.expanduser().resolve()))
    inner = shlex.quote(command)
    py = shlex.quote(str(python or resolve_stable_python()))
    return f"{py} -m scope run -w {ws} -- /bin/bash -lc {inner}"


def require_scope_run_decision(
    command: str,
    *,
    workspace: Path,
    python: Path | None = None,
) -> dict[str, str] | None:
    """If wrap mode should deny this command, return a deny hook response; else None."""
    if is_properly_scoped(command, workspace=workspace):
        return None
    wrapped = build_scoped_command(command, workspace=workspace, python=python)
    return {
        "permission": "deny",
        "rule_id": "shell.require_scope_run",
        "reason": "wrap mode requires scope run (D017/D023)",
        "user_message": (
            "Scope: shell must run under `scope run` "
            "(Cursor ignores updatedCommand — D023). Re-run the wrapped command."
        ),
        "agent_message": (
            "Scope wrap mode (require scope run): re-issue this exact command:\n"
            f"{wrapped}"
        ),
    }


def probe_wrap_rewriter(*, workspace: Path | None = None) -> tuple[bool, str]:
    """Probe: scoped command builder still emits scope run (deny-until-wrap helper)."""
    ws = workspace or Path.cwd()
    out = build_scoped_command("echo scope-wrap-probe", workspace=ws)
    ok = "scope run" in out and "scope-wrap-probe" in out
    return ok, out[:200]
