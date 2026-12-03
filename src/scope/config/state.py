"""Persisted Scope install state under ~/.scope/state.json."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName


@dataclass
class AdapterRecord:
    """Per-adapter install bookkeeping (Phase 4)."""

    backup_id: str | None = None
    original_backup_id: str | None = None
    installed_at: str | None = None
    wrap_shell_via_scope_run: bool = False
    notes: list[str] = field(default_factory=list)
    managed_files: list[str] = field(default_factory=list)

    def touch_installed(self) -> None:
        self.installed_at = datetime.now(timezone.utc).isoformat()

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> AdapterRecord:
        raw = data if isinstance(data, dict) else {}
        return cls(
            backup_id=_opt_str(raw.get("backup_id")),
            original_backup_id=_opt_str(raw.get("original_backup_id")),
            installed_at=_opt_str(raw.get("installed_at")),
            wrap_shell_via_scope_run=bool(raw.get("wrap_shell_via_scope_run", False)),
            notes=[str(x) for x in (raw.get("notes") or [])],
            managed_files=[str(x) for x in (raw.get("managed_files") or [])],
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "backup_id": self.backup_id,
            "original_backup_id": self.original_backup_id,
            "installed_at": self.installed_at,
            "wrap_shell_via_scope_run": self.wrap_shell_via_scope_run,
            "notes": list(self.notes),
        }
        if self.managed_files:
            out["managed_files"] = list(self.managed_files)
        return out


@dataclass
class ScopeState:
    version: int = 1
    # Primary / last-touched adapter (back-compat with Phase 1–3).
    adapter: str = "cursor"
    profile: ProfileName = ProfileName.BALANCED
    backup_id: str | None = None
    # First backup taken before Scope ever modified that adapter's config.
    original_backup_id: str | None = None
    installed_at: str | None = None
    project_cursor_dir: str | None = None
    notes: list[str] = field(default_factory=list)
    # D017: when true, shell allows may require scope run (Cursor / Claude).
    wrap_shell_via_scope_run: bool = False
    # Phase 4: independent install records keyed by AdapterId value.
    adapters: dict[str, AdapterRecord] = field(default_factory=dict)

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
        managed_files: list[str] | None = None,
    ) -> AdapterRecord:
        rec = self.adapters.get(adapter_id) or AdapterRecord()
        if not rec.original_backup_id:
            rec.original_backup_id = original_backup_id
        rec.backup_id = backup_id
        rec.wrap_shell_via_scope_run = wrap_shell
        if notes is not None:
            rec.notes = list(notes)
        if managed_files is not None:
            rec.managed_files = list(managed_files)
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

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScopeState:
        profile_raw = data.get("profile", ProfileName.BALANCED.value)
        try:
            profile = ProfileName(profile_raw)
        except ValueError:
            profile = ProfileName.BALANCED
        adapters_raw = data.get("adapters") or {}
        adapters: dict[str, AdapterRecord] = {}
        if isinstance(adapters_raw, dict):
            for key, value in adapters_raw.items():
                adapters[str(key)] = AdapterRecord.from_dict(
                    value if isinstance(value, dict) else {}
                )
        return cls(
            version=int(data.get("version") or 1),
            adapter=str(data.get("adapter") or "cursor"),
            profile=profile,
            backup_id=_opt_str(data.get("backup_id")),
            original_backup_id=_opt_str(data.get("original_backup_id")),
            installed_at=_opt_str(data.get("installed_at")),
            project_cursor_dir=_opt_str(data.get("project_cursor_dir")),
            notes=[str(x) for x in (data.get("notes") or [])],
            wrap_shell_via_scope_run=bool(data.get("wrap_shell_via_scope_run", False)),
            adapters=adapters,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "adapter": self.adapter,
            "profile": self.profile.value if isinstance(self.profile, ProfileName) else str(self.profile),
            "backup_id": self.backup_id,
            "original_backup_id": self.original_backup_id,
            "installed_at": self.installed_at,
            "project_cursor_dir": self.project_cursor_dir,
            "notes": list(self.notes),
            "wrap_shell_via_scope_run": self.wrap_shell_via_scope_run,
            "adapters": {k: v.to_dict() for k, v in self.adapters.items()},
        }


def _opt_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text else None


def load_state(paths: ScopePaths) -> ScopeState | None:
    if not paths.state_file.is_file():
        return None
    try:
        data = json.loads(paths.state_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    try:
        state = ScopeState.from_dict(data)
    except (TypeError, ValueError):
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
    payload: dict[str, Any] = state.to_dict()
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
