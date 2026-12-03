"""Cline PreToolUse hook script — a thin shim that execs the Scope launcher.

Cline discovers one script per event by file name (``PreToolUse.sh`` for the
CLI, ``PreToolUse`` for the extension), so there is nothing to merge into: the
script is Scope-owned and any prior user script lives in the Scope backup.
"""

from __future__ import annotations

import shlex
from pathlib import Path

SHIM_MARKER = "scope-cline-guard"
STUB_MARKER = "Scope uninstall stub"
SCRIPT_MODE = 0o755


def is_scope_shim(text: str) -> bool:
    return SHIM_MARKER in text and "run_cline_guard" in text


def is_foreign_script(text: str) -> bool:
    return not is_scope_shim(text) and STUB_MARKER not in text


def render_shim(existing: str | None, command: str) -> str:
    return (
        "#!/bin/sh\n"
        f"# {SHIM_MARKER}: delegates to the Scope launcher.\n"
        f"exec {shlex.quote(command)} \"$@\"\n"
    )


def strip(path: Path, text: str) -> str | None:
    if not is_scope_shim(text):
        return text
    from scope.adapters.cursor.runtime import allow_only_stub_script

    return allow_only_stub_script("cline")


def extract_commands(text: str) -> list[str]:
    if not is_scope_shim(text):
        return []
    for line in text.splitlines():
        if line.startswith("exec "):
            parts = shlex.split(line)
            if len(parts) >= 2:
                return [parts[1]]
    return []
