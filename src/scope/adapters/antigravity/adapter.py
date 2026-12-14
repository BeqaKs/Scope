"""Antigravity CLI AgentAdapter."""

from __future__ import annotations

from pathlib import Path

from scope.adapters.antigravity.apply import (
    apply_antigravity_profile,
    rollback_antigravity,
    uninstall_antigravity,
)
from scope.adapters.antigravity.detect import detect_antigravity
from scope.adapters.antigravity.status import antigravity_status_rows
from scope.adapters.base import AdapterId, ApplyResult, DetectResult, RollbackResult
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

DOC_URL = "https://antigravity.google/docs/hooks/"


class AntigravityAdapter:
    id = AdapterId.ANTIGRAVITY
    doc_url = DOC_URL

    def detect(self, paths: ScopePaths) -> DetectResult:
        layout = detect_antigravity(paths)
        return DetectResult(
            adapter=self.id,
            present=layout.present,
            config_dir=layout.config_dir if layout.present else None,
            detail=(
                f"{layout.app_data_dir}; hooks={layout.hooks_path}; "
                f"cli={'yes' if layout.cli_path else 'no'}"
            ),
            extras={"cli_path": str(layout.cli_path) if layout.cli_path else None},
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
        return apply_antigravity_profile(
            paths,
            profile,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            create_config_dir=create_config_dir,
            project=project,
        )

    def status_rows(self, paths: ScopePaths):
        return antigravity_status_rows(paths)

    def rollback(self, paths: ScopePaths, *, force: bool = False) -> RollbackResult:
        return rollback_antigravity(paths, force=force)

    def uninstall(self, paths: ScopePaths, *, restore: bool = True) -> list[str]:
        return uninstall_antigravity(paths, restore=restore)
