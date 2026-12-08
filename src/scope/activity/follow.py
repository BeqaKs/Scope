"""Read-only JSONL follow — missing file, truncation, and rotation safe."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class FollowStats:
    lines_ok: int = 0
    lines_bad: int = 0
    rotations: int = 0
    missing: bool = False


@dataclass
class JsonlFollower:
    """Poll a JSONL path for new complete lines.

    Read-only: never creates or truncates the log. Handles a missing file,
    truncation (size shrink), and inode rotation (logrotate-style rename).
    Unchanged size/offset skips open+read (idle-friendly for ``scope watch``).
    """

    path: Path
    _offset: int = 0
    _inode: int | None = None
    _partial: str = ""
    stats: FollowStats = field(default_factory=FollowStats)

    def reset(self) -> None:
        self._offset = 0
        self._inode = None
        self._partial = ""
        self.stats = FollowStats()

    def _stat(self) -> os.stat_result | None:
        try:
            return self.path.stat()
        except FileNotFoundError:
            return None
        except OSError:
            return None

    def poll(self) -> list[dict[str, Any]]:
        """Return newly completed JSON objects (dicts only)."""
        st = self._stat()
        if st is None:
            self.stats.missing = True
            self._offset = 0
            self._inode = None
            self._partial = ""
            return []
        self.stats.missing = False

        inode = getattr(st, "st_ino", None)
        size = st.st_size
        if self._inode is not None and inode is not None and inode != self._inode:
            self.stats.rotations += 1
            self._offset = 0
            self._partial = ""
        elif size < self._offset:
            # Truncated in place.
            self.stats.rotations += 1
            self._offset = 0
            self._partial = ""
        self._inode = inode

        # Idle fast-path: nothing new since last successful read.
        if size == self._offset and not self._partial:
            return []

        events: list[dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8", errors="replace") as fh:
            fh.seek(self._offset)
            chunk = fh.read()
            self._offset = fh.tell()

        if not chunk and not self._partial:
            return events

        text = self._partial + chunk
        if "\n" not in text:
            self._partial = text
            return events

        parts = text.split("\n")
        # Keep trailing incomplete line (no terminating newline yet).
        if text.endswith("\n"):
            self._partial = ""
            lines = parts[:-1]
        else:
            self._partial = parts[-1]
            lines = parts[:-1]

        for line in lines:
            text_line = line.strip()
            if not text_line:
                continue
            try:
                obj = json.loads(text_line)
            except json.JSONDecodeError:
                self.stats.lines_bad += 1
                continue
            if not isinstance(obj, dict):
                self.stats.lines_bad += 1
                continue
            # D045: ignore doctor/init self-test lines if any were tagged.
            from scope.activity.probe import is_probe_event

            if is_probe_event(obj):
                continue
            self.stats.lines_ok += 1
            events.append(obj)
        return events

    def poll_annotated(self, *, annotate) -> list[dict[str, Any]]:
        """Poll then annotate via ``annotate(event) -> event``."""
        return [annotate(ev) for ev in self.poll()]

    def iter_once(self) -> Iterator[dict[str, Any]]:
        yield from self.poll()
