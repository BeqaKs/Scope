"""Backup and restore Cursor config files before any Scope write."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scope.config.paths import ScopePaths


@dataclass(frozen=True)
class BackupResult:
    backup_id: str
    backup_dir: Path
    files: list[str]


def _new_backup_id() -> str:
    # Microsecond precision so rapid profile switches do not collide.
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")


def create_backup(
    paths: ScopePaths,
    sources: list[Path],
    *,
    backup_id: str | None = None,
    meta: dict[str, Any] | None = None,
) -> BackupResult:
    """Copy existing files into ~/.scope/backups/<id>/. Missing sources are skipped."""
    paths.ensure()
    bid = backup_id or _new_backup_id()
    backup_dir = paths.backups_dir / bid
    if backup_dir.exists():
        raise FileExistsError(f"backup already exists: {backup_dir}")
    files_dir = backup_dir / "files"
    files_dir.mkdir(parents=True)
    saved: list[str] = []
    manifest_files: list[dict[str, str]] = []
    for src in sources:
        if not src.is_file():
            continue
        # Preserve a stable relative key under files/
        rel = Path("user") / src.name
        dest = files_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        saved.append(str(src))
        manifest_files.append({"source": str(src), "stored_as": str(rel)})

    manifest = {
        "backup_id": bid,
        "created_at": datetime.now(UTC).isoformat(),
        "files": manifest_files,
        "meta": meta or {},
    }
    (backup_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    return BackupResult(backup_id=bid, backup_dir=backup_dir, files=saved)


def restore_backup(backup_dir: Path) -> list[str]:
    """Restore files from a backup directory. Returns restored source paths."""
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"missing manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    restored: list[str] = []
    for entry in manifest.get("files", []):
        source = Path(entry["source"])
        stored = backup_dir / "files" / entry["stored_as"]
        if not stored.is_file():
            continue
        source.parent.mkdir(parents=True, exist_ok=True)
        from scope.hardening.managed_files import unlock_for_write

        unlock_for_write(source)
        shutil.copy2(stored, source)
        restored.append(str(source))
    return restored


def latest_backup_dir(paths: ScopePaths) -> Path | None:
    if not paths.backups_dir.is_dir():
        return None
    candidates = sorted(
        [p for p in paths.backups_dir.iterdir() if p.is_dir() and (p / "manifest.json").is_file()],
        key=lambda p: p.name,
    )
    return candidates[-1] if candidates else None
