"""Detect Kiro (IDE / CLI) without modifying anything."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from scope.config.paths import ScopePaths

HOOKS_FILE_NAME = "scope-guard.json"


@dataclass(frozen=True)
class KiroLayout:
    user_dir: Path
    hooks_dir: Path
    hooks_path: Path
    present: bool
    cli_path: Path | None


def detect_kiro(paths: ScopePaths) -> KiroLayout:
    user_dir = paths.home / ".kiro"
    which = shutil.which("kiro-cli") or shutil.which("kiro")
    cli = Path(which) if which else None
    hooks_dir = user_dir / "hooks"
    return KiroLayout(
        user_dir=user_dir,
        hooks_dir=hooks_dir,
        hooks_path=hooks_dir / HOOKS_FILE_NAME,
        present=user_dir.is_dir() or cli is not None,
        cli_path=cli,
    )
