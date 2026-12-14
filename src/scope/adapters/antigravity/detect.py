"""Detect Antigravity CLI (agy) without modifying anything."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from scope.config.paths import ScopePaths

HOOKS_RELATIVE = Path(".gemini") / "config" / "hooks.json"
APP_DATA_RELATIVE = Path(".gemini") / "antigravity-cli"


@dataclass(frozen=True)
class AntigravityLayout:
    user_dir: Path
    config_dir: Path
    hooks_path: Path
    app_data_dir: Path
    present: bool
    cli_path: Path | None


def detect_antigravity(paths: ScopePaths) -> AntigravityLayout:
    """Present when ``agy`` is on PATH or ``~/.gemini/antigravity-cli`` exists.

    Hooks live in ``~/.gemini/config/hooks.json`` (not settings.json). App data
    is ``~/.gemini/antigravity-cli`` per https://antigravity.google/docs/hooks/.
    """
    gemini = paths.home / ".gemini"
    config_dir = gemini / "config"
    app_data = paths.home / APP_DATA_RELATIVE
    which = shutil.which("agy")
    cli = Path(which) if which else None
    return AntigravityLayout(
        user_dir=gemini,
        config_dir=config_dir,
        hooks_path=paths.home / HOOKS_RELATIVE,
        app_data_dir=app_data,
        present=app_data.is_dir() or cli is not None,
        cli_path=cli,
    )
