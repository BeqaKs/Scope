"""Activity JSONL paths, rotation, and read helpers (append-only, fail-open)."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

# Cap the live log so status/activity/watch stay cheap; keep a few rotated peers.
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_BACKUP_COUNT = 3
ACTIVITY_NAME = "activity.jsonl"


def activity_log_path(logs_dir: Path) -> Path:
    return logs_dir / ACTIVITY_NAME


def rotated_log_paths(
    primary: Path,
    *,
    backup_count: int = DEFAULT_BACKUP_COUNT,
) -> list[Path]:
    """Oldest → newest among existing rotated peers (``.N`` … ``.1``), excluding live."""
    found: list[Path] = []
    for n in range(backup_count, 0, -1):
        candidate = Path(f"{primary}.{n}")
        if candidate.is_file():
            found.append(candidate)
    return found


def activity_log_files(
    primary: Path,
    *,
    backup_count: int = DEFAULT_BACKUP_COUNT,
    include_rotated: bool = True,
) -> list[Path]:
    """Chronological files: oldest rotated … live ``activity.jsonl``."""
    files: list[Path] = []
    if include_rotated:
        files.extend(rotated_log_paths(primary, backup_count=backup_count))
    if primary.is_file():
        files.append(primary)
    return files


def maybe_rotate(
    path: Path,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    backup_count: int = DEFAULT_BACKUP_COUNT,
) -> bool:
    """Rename-rotate when ``path`` exceeds ``max_bytes``.

    Concurrent writers: non-blocking lock; losers skip. Fail-open — never raises
    to the guard path. Append-only; no truncate-in-place.
    """
    try:
        if max_bytes <= 0 or backup_count < 1:
            return False
        if not path.is_file():
            return False
        if path.stat().st_size < max_bytes:
            return False
    except OSError:
        return False

    lock_path = Path(f"{path}.rotate.lock")
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    except OSError as exc:
        print(f"scope: activity rotate lock open failed (continuing): {exc}", file=sys.stderr)
        return False

    flock = None
    try:
        import fcntl as _fcntl
    except ImportError:  # pragma: no cover - non-POSIX
        _fcntl = None  # type: ignore[assignment]
    try:
        if _fcntl is not None:
            try:
                _fcntl.flock(fd, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
                flock = _fcntl
            except OSError:
                return False

        try:
            if not path.is_file() or path.stat().st_size < max_bytes:
                return False
        except OSError:
            return False

        # Cascade: .(n-1) → .n ; live → .1
        for n in range(backup_count, 1, -1):
            src = Path(f"{path}.{n - 1}")
            dst = Path(f"{path}.{n}")
            if not src.is_file():
                continue
            try:
                os.replace(src, dst)
            except OSError as exc:
                print(
                    f"scope: activity rotate rename failed (continuing): {exc}",
                    file=sys.stderr,
                )
                return False
        try:
            os.replace(path, Path(f"{path}.1"))
        except OSError as exc:
            print(f"scope: activity rotate failed (continuing): {exc}", file=sys.stderr)
            return False
        # Next append recreates the live file; leave it absent so writers open "a".
        return True
    finally:
        if flock is not None:
            try:
                flock.flock(fd, flock.LOCK_UN)
            except OSError:
                pass
        try:
            os.close(fd)
        except OSError:
            pass

def iter_jsonl_lines(path: Path) -> Iterator[str]:
    """Yield non-empty stripped lines from one file (best-effort)."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                text = line.strip()
                if text:
                    yield text
    except OSError:
        return


def iter_jsonl_lines_reverse(
    path: Path,
    *,
    chunk_size: int = 64 * 1024,
) -> Iterator[str]:
    """Yield non-empty stripped lines from one file, newest first."""
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            pos = fh.tell()
            if pos == 0:
                return
            remainder = b""
            while pos > 0:
                read_at = max(0, pos - chunk_size)
                fh.seek(read_at)
                chunk = fh.read(pos - read_at)
                pos = read_at
                data = chunk + remainder
                parts = data.split(b"\n")
                remainder = parts[0]
                for raw in reversed(parts[1:]):
                    text = raw.decode("utf-8", errors="replace").strip()
                    if text:
                        yield text
            text = remainder.decode("utf-8", errors="replace").strip()
            if text:
                yield text
    except OSError:
        return


def iter_activity_text_lines(
    primary: Path,
    *,
    backup_count: int = DEFAULT_BACKUP_COUNT,
    include_rotated: bool = True,
    newest_first: bool = False,
) -> Iterator[str]:
    """Yield text lines across live + rotated logs."""
    files = activity_log_files(
        primary, backup_count=backup_count, include_rotated=include_rotated
    )
    if newest_first:
        files = list(reversed(files))
        for path in files:
            yield from iter_jsonl_lines_reverse(path)
    else:
        for path in files:
            yield from iter_jsonl_lines(path)
