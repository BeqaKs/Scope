"""Merge Scope hooks into Cursor hooks.json without destroying unrelated hooks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCOPE_HOOK_MARKER = "scope-cursor-guard"
# D087: preToolUse Write|Delete blocks agent file tools before apply;
# afterFileEdit / afterTabFileEdit inspect+revert (no pre-write for buffers).
SCOPE_HOOK_EVENTS = (
    "beforeShellExecution",
    "beforeReadFile",
    "beforeMCPExecution",
    "preToolUse",
    "afterFileEdit",
    "afterTabFileEdit",
)

# Matchers from https://cursor.com/docs/hooks (tool type strings).
SCOPE_HOOK_MATCHERS: dict[str, str] = {
    "preToolUse": "Write|Delete",
}


def is_scope_hook_entry(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    command = str(entry.get("command") or "").replace("\\", "/")
    return (
        SCOPE_HOOK_MARKER in command
        or "scope/hooks/cursor_guard" in command
        or "scope/hooks/run_cursor_guard" in command
        or command.rstrip("/").endswith("run_cursor_guard")
        or "scope-cursor-guard" in command
    )


def _scope_entry(*, guard_command: str, fail_closed: bool, event: str) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "command": guard_command,
        "failClosed": fail_closed,
    }
    matcher = SCOPE_HOOK_MATCHERS.get(event)
    if matcher:
        entry["matcher"] = matcher
    return entry


def merge_hooks(
    existing: dict[str, Any] | None,
    *,
    guard_command: str,
    fail_closed: bool = True,
) -> dict[str, Any]:
    """Return a hooks.json document with Scope entries added/replaced idempotently."""
    doc: dict[str, Any]
    if existing is None:
        doc = {"version": 1, "hooks": {}}
    else:
        doc = json.loads(json.dumps(existing))  # deep copy via JSON

    if "version" not in doc:
        doc["version"] = 1
    hooks = doc.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks.json: 'hooks' must be an object")

    for event in SCOPE_HOOK_EVENTS:
        scope_entry = _scope_entry(
            guard_command=guard_command, fail_closed=fail_closed, event=event
        )
        current = hooks.get(event)
        if current is None:
            hooks[event] = [scope_entry]
            continue
        if not isinstance(current, list):
            raise ValueError(f"hooks.json: hooks.{event} must be a list")
        kept = [e for e in current if not is_scope_hook_entry(e)]
        kept.append(dict(scope_entry))
        hooks[event] = kept

    return doc


def strip_scope_hooks(existing: dict[str, Any] | None) -> dict[str, Any] | None:
    if existing is None:
        return None
    doc = json.loads(json.dumps(existing))
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict):
        return doc
    for event in list(hooks.keys()):
        entries = hooks[event]
        if not isinstance(entries, list):
            continue
        filtered = [e for e in entries if not is_scope_hook_entry(e)]
        if filtered:
            hooks[event] = filtered
        else:
            del hooks[event]
    return doc


def write_json(path: Path, data: dict[str, Any]) -> None:
    from scope.hardening.managed_files import write_managed_json

    # D065: owner-read-only so string-scan bypasses cannot clobber hooks.json.
    write_managed_json(path, data)
