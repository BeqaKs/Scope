"""Detect Devin Local (CLI) without modifying anything."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from scope.config.paths import ScopePaths


@dataclass(frozen=True)
class DevinLayout:
    user_dir: Path
    config_path: Path
    present: bool
    cli_path: Path | None


def detect_devin(paths: ScopePaths) -> DevinLayout:
    user_dir = paths.home / ".config" / "devin"
    which = shutil.which("devin")
    cli = Path(which) if which else None
    present = user_dir.is_dir() or (paths.home / ".devin").is_dir() or cli is not None
    return DevinLayout(
        user_dir=user_dir,
        config_path=user_dir / "config.json",
        present=present,
        cli_path=cli,
    )


def project_hooks_path(project: Path) -> Path:
    return project / ".devin" / "hooks.v1.json"
