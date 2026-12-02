"""Optional Codex hooks.json merge (documented PreToolUse).

Codex requires non-managed hooks to be reviewed/trusted via `/hooks` before
they run (D033). Matcher covers Bash (incl. unified exec) and apply_patch
aliases Edit/Write per Codex 0.173 hooks docs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCOPE_HOOK_MARKER = "scope-codex-guard"
# Bash|shell|Shell → exec_command; apply_patch|Edit|Write → file edits (0.173).
SCOPE_MATCHER = "Bash|shell|Shell|apply_patch|Edit|Write"


def is_scope_hook_handler(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    command = str(entry.get("command") or "").replace("\\", "/")
    return (
        SCOPE_HOOK_MARKER in command
        or "run_codex_guard" in command
        or "scope.adapters.codex.guard" in command
    )


def is_scope_group(group: Any) -> bool:
    if not isinstance(group, dict):
        return False
    hooks = group.get("hooks")
    return isinstance(hooks, list) and any(is_scope_hook_handler(h) for h in hooks)


def merge_hooks(
    existing: dict[str, Any] | None,
    *,
    guard_command: str,
) -> dict[str, Any]:
    doc: dict[str, Any]
    if existing is None:
        doc = {}
    else:
        doc = json.loads(json.dumps(existing))

    handler = {"type": "command", "command": guard_command}
    group = {"matcher": SCOPE_MATCHER, "hooks": [handler]}
    current = doc.get("PreToolUse")
    if current is None:
        doc["PreToolUse"] = [group]
    elif not isinstance(current, list):
        raise ValueError("hooks.json: PreToolUse must be a list")
    else:
        kept = [g for g in current if not is_scope_group(g)]
        kept.append(group)
        doc["PreToolUse"] = kept
    return doc


def strip_scope_hooks(existing: dict[str, Any] | None) -> dict[str, Any] | None:
    if existing is None:
        return None
    doc = json.loads(json.dumps(existing))
    current = doc.get("PreToolUse")
    if isinstance(current, list):
        filtered = [g for g in current if not is_scope_group(g)]
        if filtered:
            doc["PreToolUse"] = filtered
        else:
            doc.pop("PreToolUse", None)
    return doc


def write_hooks(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def read_hooks(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None
