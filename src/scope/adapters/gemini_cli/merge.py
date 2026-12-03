"""Merge Scope BeforeTool hooks into ~/.gemini/settings.json without clobbering."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope.adapters.file_hook import (
    dump_json,
    group_handler_commands,
    read_json_object,
    remove_scope_entries,
    replace_scope_entry,
)

EVENT = "BeforeTool"
SCOPE_MATCHER = "run_shell_command|read_file|read_many_files|write_file|replace|list_directory"
HOOK_NAME = "scope-guard"
HOOK_TIMEOUT_MS = 15_000


def is_scope_handler(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    command = str(entry.get("command") or "").replace("\\", "/")
    return "run_gemini_guard" in command or "scope.adapters.gemini_cli.guard" in command


def is_scope_group(group: Any) -> bool:
    hooks = group.get("hooks") if isinstance(group, dict) else None
    return isinstance(hooks, list) and any(is_scope_handler(h) for h in hooks)


def render_settings(existing: str | None, command: str) -> str:
    doc = read_json_object(existing, label="settings.json")
    hooks = doc.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("'hooks' must be an object")
    group = {
        "matcher": SCOPE_MATCHER,
        "hooks": [
            {
                "name": HOOK_NAME,
                "type": "command",
                "command": command,
                "timeout": HOOK_TIMEOUT_MS,
            }
        ],
    }
    replace_scope_entry(hooks, EVENT, group, is_scope_group, label="hooks.BeforeTool")
    return dump_json(doc)


def strip(path: Path, text: str) -> str | None:
    doc = read_json_object(text, label=path.name)
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict) or not remove_scope_entries(hooks, EVENT, is_scope_group):
        return text
    if not hooks:
        doc.pop("hooks")
    return dump_json(doc) if doc else None


def extract_commands(text: str) -> list[str]:
    doc = read_json_object(text, label="settings.json")
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict):
        return []
    return group_handler_commands(hooks.get(EVENT), is_scope_handler)
