"""Opt-in shell wrap via `scope run` (D017) — rewrite helper + probe."""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path


WRAP_MARKER = "SCOPE_WRAP=1"


def wrap_enabled_from_env() -> bool:
    return os.environ.get("SCOPE_WRAP", "").strip() in {"1", "true", "yes"}


def build_scoped_command(command: str, *, workspace: Path) -> str:
    """Rewrite a shell command so Cursor would execute it under `scope run`."""
    ws = shlex.quote(str(workspace.resolve()))
    # Use the same interpreter; -m scope works when the package is installed.
    inner = shlex.quote(command)
    return (
        f"{shlex.quote(sys.executable)} -m scope run -w {ws} -- "
        f"/bin/bash -lc {inner}"
    )


def probe_wrap_rewriter(*, workspace: Path | None = None) -> tuple[bool, str]:
    """Pure probe: rewriter emits scope run for a sample command."""
    ws = workspace or Path.cwd()
    out = build_scoped_command("echo scope-wrap-probe", workspace=ws)
    ok = "-m scope run" in out and "scope-wrap-probe" in out
    return ok, out[:200]
