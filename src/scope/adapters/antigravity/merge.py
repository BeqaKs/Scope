"""Merge Scope PreToolUse into ~/.gemini/config/hooks.json (Antigravity named hooks).

Antigravity's hooks.json maps hook *names* to event configs (not a top-level
``hooks`` object). Docs: https://antigravity.google/docs/hooks/
Timeout is seconds (default 30). User/workspace hooks fail open on execution
errors — Scope's launcher must exit 0 with ``{"decision":"deny"}`` on deny.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope.adapters.file_hook import dump_json, read_json_object

EVENT = "PreToolUse"
HOOK_NAME = "scope-guard"
SCOPE_MATCHER = (
    "run_command|read_file|write_file|edit_file|call_mcp_tool|"
    "search_web|manage_task|schedule|list_resources|read_resource"
)
HOOK_TIMEOUT_SEC = 15


def is_scope_hook_block(name: str, block: Any) -> bool:
    if name == HOOK_NAME:
        return True
    if not isinstance(block, dict):
        return False
    groups = block.get(EVENT)
    if not isinstance(groups, list):
        return False
    for group in groups:
        hooks = group.get("hooks") if isinstance(group, dict) else None
        if not isinstance(hooks, list):
            continue
        for handler in hooks:
            if not isinstance(handler, dict):
                continue
            command = str(handler.get("command") or "").replace("\\", "/")
            if "run_antigravity_guard" in command or "scope.adapters.antigravity.guard" in command:
                return True
    return False


def render_hooks(existing: str | None, command: str) -> str:
    doc = read_json_object(existing, label="hooks.json")
    for key in [k for k, v in list(doc.items()) if is_scope_hook_block(str(k), v)]:
        doc.pop(key, None)
    doc[HOOK_NAME] = {
        "enabled": True,
        EVENT: [
            {
                "matcher": SCOPE_MATCHER,
                "hooks": [
                    {
                        "type": "command",
                        "command": command,
                        "timeout": HOOK_TIMEOUT_SEC,
                    }
                ],
            }
        ],
    }
    return dump_json(doc)


def strip(path: Path, text: str) -> str | None:
    doc = read_json_object(text, label=path.name)
    changed = False
    for key in [k for k, v in list(doc.items()) if is_scope_hook_block(str(k), v)]:
        doc.pop(key, None)
        changed = True
    if not changed:
        return text
    return dump_json(doc) if doc else None


def extract_commands(text: str) -> list[str]:
    doc = read_json_object(text, label="hooks.json")
    out: list[str] = []
    for name, block in doc.items():
        if not is_scope_hook_block(str(name), block) or not isinstance(block, dict):
            continue
        groups = block.get(EVENT)
        if not isinstance(groups, list):
            continue
        for group in groups:
            hooks = group.get("hooks") if isinstance(group, dict) else None
            if not isinstance(hooks, list):
                continue
            for handler in hooks:
                if not isinstance(handler, dict):
                    continue
                command = str(handler.get("command") or "")
                norm = command.replace("\\", "/")
                if "run_antigravity_guard" in norm or "scope.adapters.antigravity.guard" in norm:
                    out.append(command)
    return out
