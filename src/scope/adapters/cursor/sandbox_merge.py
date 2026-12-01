"""Merge Scope sandbox hints into Cursor sandbox.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def merge_sandbox(
    existing: dict[str, Any] | None,
    fragment: dict[str, Any],
) -> dict[str, Any]:
    """Shallow-merge fragment over existing. Does not delete unknown keys."""
    if existing is None:
        base: dict[str, Any] = {}
    else:
        if not isinstance(existing, dict):
            raise ValueError("sandbox.json must be a JSON object")
        base = dict(existing)
    for key, value in fragment.items():
        base[key] = value
    # Tag so status/uninstall can detect Scope-managed keys without wiping user extras
    managed = list(base.get("_scopeManagedKeys") or [])
    for key in fragment:
        if key not in managed and not key.startswith("_"):
            managed.append(key)
    base["_scopeManagedKeys"] = managed
    base["_scopeManaged"] = True
    return base


def strip_scope_sandbox(existing: dict[str, Any] | None) -> dict[str, Any] | None:
    if existing is None:
        return None
    if not isinstance(existing, dict):
        return existing
    data = dict(existing)
    managed = data.pop("_scopeManagedKeys", [])
    data.pop("_scopeManaged", None)
    # Only remove keys we previously wrote if they still match — safer to leave values
    # and just clear markers on uninstall when a backup restore is preferred.
    _ = managed
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
