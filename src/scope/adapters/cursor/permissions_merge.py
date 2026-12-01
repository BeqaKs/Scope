"""Merge optional permissions.json hints for profiles."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def merge_permissions(
    existing: dict[str, Any] | None,
    *,
    terminal_allowlist_extra: list[str],
) -> dict[str, Any] | None:
    """If extras is empty, return existing unchanged (including None)."""
    if not terminal_allowlist_extra:
        return existing
    if existing is None:
        base: dict[str, Any] = {}
    else:
        if not isinstance(existing, dict):
            raise ValueError("permissions.json must be a JSON object")
        base = dict(existing)
    current = list(base.get("terminalAllowlist") or [])
    for item in terminal_allowlist_extra:
        if item not in current:
            current.append(item)
    base["terminalAllowlist"] = current
    base["_scopeManaged"] = True
    return base


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
