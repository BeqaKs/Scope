"""GitHub Copilot AgentAdapter."""

from __future__ import annotations

from pathlib import Path

from scope.adapters.base import AdapterId, ApplyResult, DetectResult, RollbackResult
from scope.adapters.copilot.apply import (
    apply_copilot_profile,
    rollback_copilot,
    uninstall_copilot,
)
from scope.adapters.copilot.detect import detect_copilot
from scope.adapters.copilot.status import copilot_status_rows
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

DOC_URL = "https://docs.github.com/en/copilot/reference/hooks-reference"


class CopilotAdapter:
    id = AdapterId.COPILOT
    doc_url = DOC_URL

    def detect(self, paths: ScopePaths) -> DetectResult:
        layout = detect_copilot(paths)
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
        return apply_copilot_profile(
            paths,
            profile,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            create_config_dir=create_config_dir,
            project=project,
        )

    def status_rows(self, paths: ScopePaths):
        return copilot_status_rows(paths)

    def rollback(self, paths: ScopePaths, *, force: bool = False) -> RollbackResult:
        return rollback_copilot(paths, force=force)

    def uninstall(self, paths: ScopePaths, *, restore: bool = True) -> list[str]:
        return uninstall_copilot(paths, restore=restore)
