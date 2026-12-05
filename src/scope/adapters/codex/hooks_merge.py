"""Codex hooks.json merge — HooksFile shape (D034).

Codex 0.173 parses ``~/.codex/hooks.json`` as ``HooksFile``
(``codex-rs/config/src/hook_config.rs``): ``#[serde(deny_unknown_fields)]``
with only ``description`` and ``hooks`` at the top level. Events such as
``PreToolUse`` must live under ``hooks``. Legacy Scope files that put
``PreToolUse`` at the root fail to parse and never appear in ``/hooks``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCOPE_HOOK_MARKER = "scope-codex-guard"
# Bash|shell|Shell → exec_command; apply_patch|Edit|Write → file edits (0.173).
SCOPE_MATCHER = "Bash|shell|Shell|apply_patch|Edit|Write|Read"
SCOPE_STATUS_MESSAGE = "Scope guard"

# HooksFile top-level keys only (deny_unknown_fields in Codex 0.173).
HOOKS_FILE_TOP_LEVEL_KEYS = frozenset({"description", "hooks"})

# HookEventsToml event names (used when migrating legacy top-level files).
HOOK_EVENT_NAMES = frozenset(
    {
        "PreModelRequest",
        "PostModelRequest",
        "PreToolUse",
        "PermissionRequest",
        "PostToolUse",
        "PreCompact",
        "PostCompact",
        "SessionStart",
        "SessionEnd",
        "UserPromptSubmit",
        "SubagentStart",
        "SubagentStop",
        "Stop",
        "Interrupt",
    }
)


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


def is_legacy_top_level_hooks(doc: dict[str, Any]) -> bool:
    """True when event names sit at the root (pre-D034 Scope shape)."""
    return any(key in HOOK_EVENT_NAMES for key in doc)


def validate_hooks_file(doc: Any) -> tuple[bool, str]:
    """Validate against Codex 0.173 HooksFile (deny unknown top-level keys)."""
    if not isinstance(doc, dict):
        return False, "hooks.json must be a JSON object"
    unknown = sorted(set(doc.keys()) - HOOKS_FILE_TOP_LEVEL_KEYS)
    if unknown:
        return (
            False,
            "hooks.json is not a Codex HooksFile (unknown top-level keys: "
            f"{', '.join(unknown)}); Codex 0.173 only allows description/hooks — "
            "Codex cannot parse this file so /hooks will show nothing",
        )
    hooks = doc.get("hooks", {})
    if hooks is None:
        hooks = {}
    if not isinstance(hooks, dict):
        return False, "hooks.json: hooks must be an object"
    if "description" in doc and doc["description"] is not None:
        if not isinstance(doc["description"], str):
            return False, "hooks.json: description must be a string"
    return True, "ok: HooksFile shape"


def events_map(doc: dict[str, Any]) -> dict[str, Any]:
    """Return the event map (``hooks`` object), migrating legacy root events."""
    if is_legacy_top_level_hooks(doc):
        events: dict[str, Any] = {}
        if isinstance(doc.get("hooks"), dict):
            events.update(doc["hooks"])
        for key in HOOK_EVENT_NAMES:
            if key in doc:
                events[key] = doc[key]
        return events
    hooks = doc.get("hooks")
    if isinstance(hooks, dict):
        return hooks
    return {}


def normalize_to_hooks_file(doc: dict[str, Any] | None) -> dict[str, Any]:
    """Return a HooksFile-shaped document, migrating legacy top-level events."""
    if doc is None:
        return {"hooks": {}}
    raw = json.loads(json.dumps(doc))
    if not isinstance(raw, dict):
        return {"hooks": {}}

    description = raw.get("description")
    events = events_map(raw)
    out: dict[str, Any] = {"hooks": events}
    if isinstance(description, str):
        out["description"] = description
    return out


def pretooluse_groups(doc: dict[str, Any] | None) -> list[Any]:
    if not isinstance(doc, dict):
        return []
    events = events_map(doc)
    groups = events.get("PreToolUse")
    return groups if isinstance(groups, list) else []


def merge_hooks(
    existing: dict[str, Any] | None,
    *,
    guard_command: str,
) -> dict[str, Any]:
    doc = normalize_to_hooks_file(existing)
    events = doc["hooks"]
    if not isinstance(events, dict):
        events = {}
        doc["hooks"] = events

    handler = {
        "type": "command",
        "command": guard_command,
        "statusMessage": SCOPE_STATUS_MESSAGE,
    }
    group = {"matcher": SCOPE_MATCHER, "hooks": [handler]}
    current = events.get("PreToolUse")
    if current is None:
        events["PreToolUse"] = [group]
    elif not isinstance(current, list):
        raise ValueError("hooks.json: hooks.PreToolUse must be a list")
    else:
        kept = [g for g in current if not is_scope_group(g)]
        kept.append(group)
        events["PreToolUse"] = kept
    return doc


def strip_scope_hooks(existing: dict[str, Any] | None) -> dict[str, Any] | None:
    if existing is None:
        return None
    doc = normalize_to_hooks_file(existing)
    events = doc.get("hooks")
    if not isinstance(events, dict):
        return doc
    current = events.get("PreToolUse")
    if isinstance(current, list):
        filtered = [g for g in current if not is_scope_group(g)]
        if filtered:
            events["PreToolUse"] = filtered
        else:
            events.pop("PreToolUse", None)
    if not events and "description" not in doc:
        return {"hooks": {}}
    return doc


def write_hooks(path: Path, data: dict[str, Any]) -> None:
    from scope.hardening.managed_files import write_managed_json

    # D065: owner-read-only Scope-owned HooksFile.
    write_managed_json(path, data)


def read_hooks(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None
