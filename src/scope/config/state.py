"""Persisted Scope install state under ~/.scope/state.json."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName


class AdapterRecord(BaseModel):
    """Per-adapter install bookkeeping (Phase 4)."""

    backup_id: str | None = None
    original_backup_id: str | None = None
    installed_at: str | None = None
    wrap_shell_via_scope_run: bool = False
    notes: list[str] = Field(default_factory=list)

    def touch_installed(self) -> None:
        self.installed_at = datetime.now(timezone.utc).isoformat()


class ScopeState(BaseModel):
    version: int = 1
    # Primary / last-touched adapter (back-compat with Phase 1–3).
    adapter: str = "cursor"
    profile: ProfileName = ProfileName.BALANCED
    backup_id: str | None = None
    # First backup taken before Scope ever modified that adapter's config.
    original_backup_id: str | None = None
    installed_at: str | None = None
    project_cursor_dir: str | None = None
    notes: list[str] = Field(default_factory=list)
    # D017: when true, shell allows may require scope run (Cursor / Claude).
    wrap_shell_via_scope_run: bool = False
    # Phase 4: independent install records keyed by AdapterId value.
    adapters: dict[str, AdapterRecord] = Field(default_factory=dict)

    def touch_installed(self) -> None:
        self.installed_at = datetime.now(timezone.utc).isoformat()

    def record_for(self, adapter_id: str) -> AdapterRecord | None:
        return self.adapters.get(adapter_id)

    def upsert_adapter(
        self,
        adapter_id: str,
        *,
        backup_id: str,
        original_backup_id: str,
        wrap_shell: bool,
        notes: list[str] | None = None,
    ) -> AdapterRecord:
        rec = self.adapters.get(adapter_id) or AdapterRecord()
        if not rec.original_backup_id:
            rec.original_backup_id = original_backup_id
        rec.backup_id = backup_id
        rec.wrap_shell_via_scope_run = wrap_shell
        if notes is not None:
            rec.notes = list(notes)
        rec.touch_installed()
        self.adapters[adapter_id] = rec
        # Mirror cursor fields for back-compat when Cursor is the target.
        self.adapter = adapter_id
        if adapter_id == "cursor":
            self.backup_id = backup_id
            self.original_backup_id = rec.original_backup_id
            self.wrap_shell_via_scope_run = wrap_shell
            self.touch_installed()
        return rec


def load_state(paths: ScopePaths) -> ScopeState | None:
    if not paths.state_file.is_file():
        return None
    try:
        data = json.loads(paths.state_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    try:
        state = ScopeState.model_validate(data)
    except Exception:
        return None
    # Migrate pre-Phase-4 states: ensure adapters.cursor mirrors top-level.
    if state.backup_id and "cursor" not in state.adapters and state.adapter == "cursor":
        state.adapters["cursor"] = AdapterRecord(
            backup_id=state.backup_id,
            original_backup_id=state.original_backup_id,
            installed_at=state.installed_at,
            wrap_shell_via_scope_run=state.wrap_shell_via_scope_run,
            notes=list(state.notes),
        )
    return state


def save_state(paths: ScopePaths, state: ScopeState) -> None:
    paths.ensure()
    payload: dict[str, Any] = state.model_dump(mode="json")
    paths.state_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def clear_state(paths: ScopePaths) -> None:
    if paths.state_file.is_file():
        paths.state_file.unlink()


def clear_adapter_state(paths: ScopePaths, adapter_id: str) -> ScopeState | None:
    """Drop one adapter record; clear whole state if none remain."""
    state = load_state(paths)
    if not state:
        return None
    state.adapters.pop(adapter_id, None)
    if adapter_id == "cursor":
        state.backup_id = None
        state.original_backup_id = None
        state.installed_at = None
        state.wrap_shell_via_scope_run = False
        state.project_cursor_dir = None
    if not state.adapters:
        clear_state(paths)
        return None
    if state.adapter == adapter_id:
        state.adapter = next(iter(state.adapters))
    save_state(paths, state)
    return state
