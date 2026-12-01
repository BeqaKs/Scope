"""Persisted Scope install state under ~/.scope/state.json."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName


class ScopeState(BaseModel):
    version: int = 1
    adapter: str = "cursor"
    profile: ProfileName = ProfileName.BALANCED
    backup_id: str | None = None
    # First backup taken before Scope ever modified Cursor config.
    original_backup_id: str | None = None
    installed_at: str | None = None
    project_cursor_dir: str | None = None
    notes: list[str] = Field(default_factory=list)
    # D017: when true, shell allows may rewrite via updatedCommand → scope run.
    wrap_shell_via_scope_run: bool = False

    def touch_installed(self) -> None:
        self.installed_at = datetime.now(timezone.utc).isoformat()


def load_state(paths: ScopePaths) -> ScopeState | None:
    if not paths.state_file.is_file():
        return None
    try:
        data = json.loads(paths.state_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    try:
        return ScopeState.model_validate(data)
    except Exception:
        return None


def save_state(paths: ScopePaths, state: ScopeState) -> None:
    paths.ensure()
    payload: dict[str, Any] = state.model_dump(mode="json")
    paths.state_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def clear_state(paths: ScopePaths) -> None:
    if paths.state_file.is_file():
        paths.state_file.unlink()
