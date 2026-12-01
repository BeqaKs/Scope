"""Side manifest for Scope-managed Cursor keys (never embed markers in Cursor files)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scope.config.paths import ScopePaths

MANIFEST_NAME = "cursor_user.json"


def managed_dir(paths: ScopePaths) -> Path:
    return paths.scope_home / "managed"


def manifest_path(paths: ScopePaths) -> Path:
    return managed_dir(paths) / MANIFEST_NAME


def load_manifest(paths: ScopePaths) -> dict[str, Any]:
    path = manifest_path(paths)
    if not path.is_file():
        return {"version": 1, "sandbox_keys": [], "permissions_keys": [], "hooks_events": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"version": 1, "sandbox_keys": [], "permissions_keys": [], "hooks_events": []}
    if not isinstance(data, dict):
        return {"version": 1, "sandbox_keys": [], "permissions_keys": [], "hooks_events": []}
    data.setdefault("version", 1)
    data.setdefault("sandbox_keys", [])
    data.setdefault("permissions_keys", [])
    data.setdefault("hooks_events", [])
    return data


def save_manifest(paths: ScopePaths, data: dict[str, Any]) -> None:
    managed_dir(paths).mkdir(parents=True, exist_ok=True)
    manifest_path(paths).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def clear_manifest(paths: ScopePaths) -> None:
    path = manifest_path(paths)
    if path.is_file():
        path.unlink()


def strip_embedded_scope_markers(doc: dict[str, Any] | None) -> tuple[dict[str, Any] | None, list[str]]:
    """Remove legacy _scopeManaged* keys; return cleaned doc and recovered managed key names."""
    if doc is None:
        return None, []
    if not isinstance(doc, dict):
        return doc, []
    data = dict(doc)
    recovered: list[str] = []
    embedded = data.pop("_scopeManagedKeys", None)
    if isinstance(embedded, list):
        recovered.extend(str(x) for x in embedded if not str(x).startswith("_"))
    data.pop("_scopeManaged", None)
    # Drop any other _scope* keys we may have written
    for key in list(data.keys()):
        if key.startswith("_scope"):
            data.pop(key, None)
    return data, recovered


def record_sandbox_keys(paths: ScopePaths, keys: list[str]) -> None:
    data = load_manifest(paths)
    managed = list(data.get("sandbox_keys") or [])
    for key in keys:
        if key not in managed and not key.startswith("_"):
            managed.append(key)
    data["sandbox_keys"] = managed
    save_manifest(paths, data)


def record_permissions_keys(paths: ScopePaths, keys: list[str]) -> None:
    data = load_manifest(paths)
    managed = list(data.get("permissions_keys") or [])
    for key in keys:
        if key not in managed and not key.startswith("_"):
            managed.append(key)
    data["permissions_keys"] = managed
    save_manifest(paths, data)


def record_hooks_events(paths: ScopePaths, events: list[str]) -> None:
    data = load_manifest(paths)
    data["hooks_events"] = list(events)
    save_manifest(paths, data)


def is_sandbox_managed(paths: ScopePaths, sandbox_doc: dict[str, Any] | None) -> bool:
    if sandbox_doc and sandbox_doc.get("_scopeManaged"):
        return True
    data = load_manifest(paths)
    return bool(data.get("sandbox_keys"))


def save_last_applied_hashes(paths: ScopePaths, hashes: dict[str, str]) -> None:
    data = load_manifest(paths)
    data["last_applied_hashes"] = hashes
    save_manifest(paths, data)


def load_last_applied_hashes(paths: ScopePaths) -> dict[str, str]:
    data = load_manifest(paths)
    raw = data.get("last_applied_hashes") or {}
    return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
