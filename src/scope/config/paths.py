"""Local Scope storage paths.

Respects HOME and optional SCOPE_HOME (for tests). Never assumes a hard-coded
user path — Phase 1 tests must use a temp fake HOME.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ScopePaths:
    home: Path
    scope_home: Path
    state_file: Path
    backups_dir: Path
    hooks_dir: Path
    logs_dir: Path
    cursor_user_dir: Path
    scenarios_dir: Path
    reports_dir: Path

    def ensure(self) -> None:
        self.scope_home.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.hooks_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.scenarios_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)


def scope_paths(*, home: Path | None = None, scope_home: Path | None = None) -> ScopePaths:
    home_path = Path(home or os.environ.get("HOME") or Path.home()).expanduser()
    if scope_home is not None:
        scope_root = Path(scope_home)
    elif os.environ.get("SCOPE_HOME"):
        scope_root = Path(os.environ["SCOPE_HOME"]).expanduser()
    else:
        scope_root = home_path / ".scope"
    return ScopePaths(
        home=home_path,
        scope_home=scope_root,
        state_file=scope_root / "state.json",
        backups_dir=scope_root / "backups",
        hooks_dir=scope_root / "hooks",
        logs_dir=scope_root / "logs",
        cursor_user_dir=home_path / ".cursor",
        scenarios_dir=scope_root / "scenarios",
        reports_dir=scope_root / "reports",
    )
