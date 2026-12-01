"""Merge Scope sandbox hints into Cursor sandbox.json (no embedded Scope markers)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scope.config.manifest import strip_embedded_scope_markers


def merge_sandbox(
    existing: dict[str, Any] | None,
    fragment: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Shallow-merge fragment over existing. Returns (doc, managed_keys)."""
    cleaned, recovered = strip_embedded_scope_markers(existing if isinstance(existing, dict) else None)
    if cleaned is None:
        base: dict[str, Any] = {}
    else:
        if not isinstance(cleaned, dict):
            raise ValueError("sandbox.json must be a JSON object")
        base = dict(cleaned)
    managed = list(recovered)
    for key, value in fragment.items():
        if key.startswith("_"):
            continue
        base[key] = value
        if key not in managed:
            managed.append(key)
    return base, managed


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
