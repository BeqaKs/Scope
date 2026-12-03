"""Scope PreToolUse hooks in ~/.kiro/hooks/scope-guard.json (hook file schema v1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope.adapters.file_hook import (
    HOOK_TIMEOUT_SEC,
    dump_json,
    read_json_object,
)

SCHEMA_VERSION = "v1"
TRIGGER = "PreToolUse"
HOOK_NAME_PREFIX = "scope-guard"
# Kiro categories: shell / read / write tool families (matcher accepts a category tag).
SCOPE_MATCHERS = ("shell", "read", "write")


def is_scope_hook(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    action = entry.get("action")
    command = str(action.get("command") or "") if isinstance(action, dict) else ""
    command = command.replace("\\", "/")
    return "run_kiro_guard" in command or "scope.adapters.kiro.guard" in command


def _hook(matcher: str, command: str) -> dict[str, Any]:
    return {
        "name": f"{HOOK_NAME_PREFIX}-{matcher}",
        "description": "Scope policy guard",
        "trigger": TRIGGER,
        "matcher": matcher,
        "action": {"type": "command", "command": command},
        "timeout": HOOK_TIMEOUT_SEC,
    }


def _hooks_list(doc: dict[str, Any]) -> list[Any]:
    hooks = doc.get("hooks")
    if hooks is None:
        return []
    if not isinstance(hooks, list):
        raise ValueError("'hooks' must be a list")
    return hooks


def render_hooks_file(existing: str | None, command: str) -> str:
    doc = read_json_object(existing, label="scope-guard.json")
    kept = [h for h in _hooks_list(doc) if not is_scope_hook(h)]
    doc["version"] = doc.get("version") or SCHEMA_VERSION
    doc["hooks"] = [*kept, *(_hook(m, command) for m in SCOPE_MATCHERS)]
    return dump_json(doc)


def strip(path: Path, text: str) -> str | None:
    doc = read_json_object(text, label=path.name)
    current = _hooks_list(doc)
    kept = [h for h in current if not is_scope_hook(h)]
    if len(kept) == len(current):
        return text
    if kept:
        doc["hooks"] = kept
        return dump_json(doc)
    doc.pop("hooks", None)
    return dump_json(doc) if set(doc) - {"version"} else None


def extract_commands(text: str) -> list[str]:
    doc = read_json_object(text, label="scope-guard.json")
    return [
        str(h["action"].get("command") or "")
        for h in _hooks_list(doc)
        if is_scope_hook(h)
    ]
