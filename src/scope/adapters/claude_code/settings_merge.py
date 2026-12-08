"""Merge Scope PreToolUse hooks into ~/.claude/settings.json without clobbering."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCOPE_HOOK_MARKER = "scope-claude-guard"
SCOPE_MATCHER = (
    "Bash|PowerShell|Monitor|Write|Edit|Read|NotebookEdit|MultiEdit|"
    "WebFetch|WebSearch"
)
SCOPE_HOOK_EVENT = "PreToolUse"


def is_scope_hook_handler(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    command = str(entry.get("command") or "").replace("\\", "/")
    return (
        SCOPE_HOOK_MARKER in command
        or "run_claude_guard" in command
        or "scope.adapters.claude_code.guard" in command
        or "scope/hooks/run_claude_guard" in command
    )


def is_scope_matcher_group(group: Any) -> bool:
    if not isinstance(group, dict):
        return False
    hooks = group.get("hooks")
    if isinstance(hooks, list) and any(is_scope_hook_handler(h) for h in hooks):
        return True
    return False


def merge_hooks(
    existing: dict[str, Any] | None,
    *,
    guard_command: str,
    fail_closed: bool = True,
) -> dict[str, Any]:
    """Return settings.json with Scope PreToolUse handler added/replaced idempotently."""
    doc: dict[str, Any]
    if existing is None:
        doc = {}
    else:
        doc = json.loads(json.dumps(existing))

    hooks_root = doc.setdefault("hooks", {})
    if not isinstance(hooks_root, dict):
        raise ValueError("settings.json: 'hooks' must be an object")

    handler: dict[str, Any] = {
        "type": "command",
        "command": guard_command,
    }
    if fail_closed:
        # Claude Code docs: onFailure "block" fails closed on timeout/crash.
        handler["onFailure"] = "block"

    group = {
        "matcher": SCOPE_MATCHER,
        "hooks": [handler],
    }

    current = hooks_root.get(SCOPE_HOOK_EVENT)
    if current is None:
        hooks_root[SCOPE_HOOK_EVENT] = [group]
    elif not isinstance(current, list):
        raise ValueError(f"settings.json: hooks.{SCOPE_HOOK_EVENT} must be a list")
    else:
        kept = [g for g in current if not is_scope_matcher_group(g)]
        kept.append(group)
        hooks_root[SCOPE_HOOK_EVENT] = kept

    return doc


def strip_scope_hooks(existing: dict[str, Any] | None) -> dict[str, Any] | None:
    if existing is None:
        return None
    doc = json.loads(json.dumps(existing))
    hooks_root = doc.get("hooks")
    if not isinstance(hooks_root, dict):
        return doc
    current = hooks_root.get(SCOPE_HOOK_EVENT)
    if isinstance(current, list):
        filtered = [g for g in current if not is_scope_matcher_group(g)]
        if filtered:
            hooks_root[SCOPE_HOOK_EVENT] = filtered
        else:
            del hooks_root[SCOPE_HOOK_EVENT]
    if not hooks_root:
        doc.pop("hooks", None)
    return doc


def preserve_permissions(existing: dict[str, Any] | None) -> dict[str, Any]:
    """Never loosen deny/ask; optionally tighten outside-workspace blocks.

    Returns a permissions object suitable for merge into settings. Caller must
    merge into the full settings doc — this does not drop unrelated keys.
    """
    if existing is None:
        base: dict[str, Any] = {}
    else:
        perms = existing.get("permissions")
        base = dict(perms) if isinstance(perms, dict) else {}

    # Tightening only for writes-outside (policy/hook also covers sensitive reads).
    key = "blockWritesOutsideWorkingDirectories"
    if key not in base or base.get(key) is False:
        base[key] = True

    # Preserve deny/ask/allow lists exactly (copy); never remove entries.
    for list_key in ("deny", "ask", "allow"):
        if list_key in base and isinstance(base[list_key], list):
            base[list_key] = list(base[list_key])
    return base


def merge_settings(
    existing: dict[str, Any] | None,
    *,
    guard_command: str,
    fail_closed: bool = True,
    tighten_permissions: bool = True,
) -> dict[str, Any]:
    doc = merge_hooks(existing, guard_command=guard_command, fail_closed=fail_closed)
    if tighten_permissions:
        doc["permissions"] = preserve_permissions(doc)
    return doc


def write_settings(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
