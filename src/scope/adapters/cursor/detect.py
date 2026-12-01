"""Detect Cursor config locations without modifying anything."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scope.config.paths import ScopePaths


CURSOR_FILES = ("hooks.json", "sandbox.json", "permissions.json")


@dataclass(frozen=True)
class CursorLayout:
    user_dir: Path
    project_dir: Path | None
    present: bool
    files: dict[str, Path]
    missing: list[str]

    def read_json(self, name: str) -> dict[str, Any] | list[Any] | None:
        path = self.files.get(name)
        if path is None or not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None


def detect_cursor(
    paths: ScopePaths,
    *,
    project_dir: Path | None = None,
) -> CursorLayout:
    user_dir = paths.cursor_user_dir
    files: dict[str, Path] = {}
    missing: list[str] = []
    for name in CURSOR_FILES:
        candidate = user_dir / name
        if candidate.is_file():
            files[name] = candidate
        else:
            missing.append(str(candidate))

    project_cursor: Path | None = None
    if project_dir is not None:
        project_cursor = project_dir / ".cursor"
        for name in CURSOR_FILES:
            candidate = project_cursor / name
            key = f"project:{name}"
            if candidate.is_file():
                files[key] = candidate
            else:
                missing.append(str(candidate))

    present = user_dir.is_dir() or bool(files)
    return CursorLayout(
        user_dir=user_dir,
        project_dir=project_cursor,
        present=present,
        files=files,
        missing=missing,
    )
