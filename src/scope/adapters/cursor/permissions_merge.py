"""Merge optional permissions.json hints for profiles (no embedded Scope markers)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scope.config.manifest import strip_embedded_scope_markers


def merge_permissions(
    existing: dict[str, Any] | None,
    *,
    terminal_allowlist_extra: list[str],
) -> tuple[dict[str, Any] | None, list[str]]:
    """If extras is empty, return cleaned existing (markers stripped) and no new keys."""
    cleaned, _recovered = strip_embedded_scope_markers(existing if isinstance(existing, dict) else None)
    if not terminal_allowlist_extra:
        return cleaned, []
    if cleaned is None:
        base: dict[str, Any] = {}
    else:
        if not isinstance(cleaned, dict):
            raise ValueError("permissions.json must be a JSON object")
        base = dict(cleaned)
    current = list(base.get("terminalAllowlist") or [])
    for item in terminal_allowlist_extra:
        if item not in current:
            current.append(item)
    base["terminalAllowlist"] = current
    return base, ["terminalAllowlist"]


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
