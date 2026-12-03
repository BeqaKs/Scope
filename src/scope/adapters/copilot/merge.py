"""Scope preToolUse entry in ~/.copilot/hooks/scope-guard.json."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope.adapters.file_hook import (
    HOOK_TIMEOUT_SEC,
    dump_json,
    read_json_object,
    remove_scope_entries,
    replace_scope_entry,
)

EVENT = "preToolUse"
SCOPE_MATCHER = "bash|powershell|view|create|edit|apply_patch|str_replace_editor"
FILE_VERSION = 1


def is_scope_entry(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    command = " ".join(str(entry.get(k) or "") for k in ("command", "bash", "powershell"))
    command = command.replace("\\", "/")
    return "run_copilot_guard" in command or "scope.adapters.copilot.guard" in command


def render_hooks_file(existing: str | None, command: str) -> str:
    doc = read_json_object(existing, label="scope-guard.json")
    doc.setdefault("version", FILE_VERSION)
    hooks = doc.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("'hooks' must be an object")
    entry = {
        "type": "command",
        "command": command,
        "matcher": SCOPE_MATCHER,
        "timeoutSec": HOOK_TIMEOUT_SEC,
    }
    replace_scope_entry(hooks, EVENT, entry, is_scope_entry, label="hooks.preToolUse")
    return dump_json(doc)


def strip(path: Path, text: str) -> str | None:
    doc = read_json_object(text, label=path.name)
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict) or not remove_scope_entries(hooks, EVENT, is_scope_entry):
        return text
    if not hooks:
        doc.pop("hooks")
    return dump_json(doc) if set(doc) - {"version"} else None


def extract_commands(text: str) -> list[str]:
    doc = read_json_object(text, label="scope-guard.json")
    hooks = doc.get("hooks")
    entries = hooks.get(EVENT) if isinstance(hooks, dict) else None
    if not isinstance(entries, list):
        return []
    return [str(e.get("command") or "") for e in entries if is_scope_entry(e)]
