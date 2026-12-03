"""Detect Gemini CLI without modifying anything."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from scope.config.paths import ScopePaths


@dataclass(frozen=True)
class GeminiLayout:
    user_dir: Path
    settings_path: Path
    present: bool
    cli_path: Path | None


def detect_gemini(paths: ScopePaths) -> GeminiLayout:
    user_dir = paths.home / ".gemini"
    which = shutil.which("gemini")
    cli = Path(which) if which else None
    return GeminiLayout(
        user_dir=user_dir,
        settings_path=user_dir / "settings.json",
        present=user_dir.is_dir() or cli is not None,
        cli_path=cli,
    )
