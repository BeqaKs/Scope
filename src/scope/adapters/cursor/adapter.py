"""Cursor AgentAdapter — wraps existing detect/apply/status/rollback."""

from __future__ import annotations

from pathlib import Path

from scope.adapters.base import (
    AdapterId,
    ApplyResult,
    DetectResult,
    RollbackResult,
)
from scope.adapters.cursor.apply import apply_profile, rollback_to_original
from scope.adapters.cursor.detect import detect_cursor
from scope.adapters.cursor.status import cursor_status_rows
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

# https://cursor.com/docs/hooks
DOC_URL = "https://cursor.com/docs/hooks"


class CursorAdapter:
    id = AdapterId.CURSOR
    doc_url = DOC_URL

    def detect(self, paths: ScopePaths) -> DetectResult:
        layout = detect_cursor(paths)
        return DetectResult(
            adapter=self.id,
            present=layout.present,
            config_dir=layout.user_dir if layout.present else None,
            detail=str(layout.user_dir),
        )

    def apply(
        self,
        paths: ScopePaths,
        profile: ProfileName | str,
        *,
        wrap_shell: bool | None = None,
        rebuild_runtime: bool = False,
        create_config_dir: bool = True,
        project: Path | None = None,
    ) -> ApplyResult:
        return apply_profile(
            paths,
            profile,
            project_dir=project,
            create_cursor_dir=create_config_dir,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
        )

    def status_rows(self, paths: ScopePaths):
        return cursor_status_rows(paths)

    def rollback(self, paths: ScopePaths, *, force: bool = False) -> RollbackResult:
        restored = rollback_to_original(paths, force=force)
        from scope.config.state import load_state

        state = load_state(paths)
        bid = ""
        if state:
            rec = state.record_for("cursor")
            bid = (
                (rec.original_backup_id or rec.backup_id)
                if rec
                else (state.original_backup_id or state.backup_id)
            ) or ""
        return RollbackResult(
            adapter=self.id,
            backup_id=bid,
            restored=list(restored),
            force=force,
        )
