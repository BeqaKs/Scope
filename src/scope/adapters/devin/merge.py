"""Merge Scope PreToolUse hooks into Devin Local config (hooks.v1.json shape)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope.adapters.file_hook import (
    HOOK_TIMEOUT_SEC,
    dump_json,
    group_handler_commands,
    read_json_object,
    remove_scope_entries,
    replace_scope_entry,
)

EVENT = "PreToolUse"
SCOPE_MATCHER = "^(exec|read|write|edit|apply_patch|notebook_read|notebook_edit)$"
HOOKS_FILE_NAME = "hooks.v1.json"


def is_scope_handler(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    command = str(entry.get("command") or "").replace("\\", "/")
    return "run_devin_guard" in command or "scope.adapters.devin.guard" in command


def is_scope_group(group: Any) -> bool:
    hooks = group.get("hooks") if isinstance(group, dict) else None
    return isinstance(hooks, list) and any(is_scope_handler(h) for h in hooks)


def _group(command: str) -> dict[str, Any]:
    return {
        "matcher": SCOPE_MATCHER,
        "hooks": [{"type": "command", "command": command, "timeout": HOOK_TIMEOUT_SEC}],
    }


def _hooks_object(doc: dict[str, Any], path: Path | None) -> dict[str, Any]:
    if path is not None and path.name == HOOKS_FILE_NAME:
        return doc
    hooks = doc.get("hooks")
    return hooks if isinstance(hooks, dict) else {}


def render_config(existing: str | None, command: str) -> str:
    """User ``config.json``: hooks nested under the ``hooks`` key."""
    doc = read_json_object(existing, label="config.json")
    hooks = doc.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("'hooks' must be an object")
    replace_scope_entry(hooks, EVENT, _group(command), is_scope_group, label="hooks.PreToolUse")
    return dump_json(doc)


def render_hooks_file(existing: str | None, command: str) -> str:
    """Project ``.devin/hooks.v1.json``: the whole file is the hooks object."""
    doc = read_json_object(existing, label="hooks.v1.json")
    replace_scope_entry(doc, EVENT, _group(command), is_scope_group, label="PreToolUse")
    return dump_json(doc)


def strip(path: Path, text: str) -> str | None:
    doc = read_json_object(text, label=path.name)
    whole_file = path.name == HOOKS_FILE_NAME
    hooks = _hooks_object(doc, path)
    if not remove_scope_entries(hooks, EVENT, is_scope_group):
        return text
    if not whole_file and not hooks:
        doc.pop("hooks", None)
    return dump_json(doc) if doc else None


def extract_commands(text: str) -> list[str]:
    doc = read_json_object(text, label="devin config")
    commands: list[str] = []
    for container in (doc, doc.get("hooks")):
        if isinstance(container, dict):
            commands.extend(group_handler_commands(container.get(EVENT), is_scope_handler))
    return commands
