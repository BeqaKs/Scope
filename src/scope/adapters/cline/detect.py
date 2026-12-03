"""Detect Cline (CLI and VS Code extension) without modifying anything."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from scope.config.paths import ScopePaths

SCRIPT_NAME_CLI = "PreToolUse.sh"
SCRIPT_NAME_EXTENSION = "PreToolUse"


@dataclass(frozen=True)
class ClineLayout:
    user_dir: Path
    cli_script: Path
    present: bool
    cli_path: Path | None


def detect_cline(paths: ScopePaths) -> ClineLayout:
    user_dir = paths.home / ".cline"
    which = shutil.which("cline")
    cli = Path(which) if which else None
    present = (
        user_dir.is_dir()
        or (paths.home / ".clinerules").is_dir()
        or (paths.home / "Documents" / "Cline").is_dir()
        or cli is not None
    )
    return ClineLayout(
        user_dir=user_dir,
        cli_script=user_dir / "hooks" / SCRIPT_NAME_CLI,
        present=present,
        cli_path=cli,
    )


def project_hook_script(project: Path) -> Path:
    return project / ".clinerules" / "hooks" / SCRIPT_NAME_EXTENSION
