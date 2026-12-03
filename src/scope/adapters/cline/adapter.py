"""Cline AgentAdapter."""

from __future__ import annotations

from pathlib import Path

from scope.adapters.base import AdapterId, ApplyResult, DetectResult, RollbackResult
from scope.adapters.cline.apply import apply_cline_profile, rollback_cline, uninstall_cline
from scope.adapters.cline.detect import detect_cline
from scope.adapters.cline.status import cline_status_rows
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

DOC_URL = "https://docs.cline.bot/customization/clineignore"


class ClineAdapter:
    id = AdapterId.CLINE
    doc_url = DOC_URL

    def detect(self, paths: ScopePaths) -> DetectResult:
        layout = detect_cline(paths)
        return DetectResult(
            adapter=self.id,
            present=layout.present,
            config_dir=layout.user_dir if layout.present else None,
            detail=f"{layout.user_dir}; cli={'yes' if layout.cli_path else 'no'}",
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
        return apply_cline_profile(
            paths,
            profile,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            create_config_dir=create_config_dir,
            project=project,
        )

    def status_rows(self, paths: ScopePaths):
        return cline_status_rows(paths)

    def rollback(self, paths: ScopePaths, *, force: bool = False) -> RollbackResult:
        return rollback_cline(paths, force=force)

    def uninstall(self, paths: ScopePaths, *, restore: bool = True) -> list[str]:
        return uninstall_cline(paths, restore=restore)
