"""Claude Code AgentAdapter — wraps existing detect/apply/status/rollback."""

from __future__ import annotations

from pathlib import Path

from scope.adapters.base import (
    AdapterId,
    ApplyResult,
    DetectResult,
    RollbackResult,
)
from scope.adapters.claude_code.apply import apply_claude_profile, rollback_claude
from scope.adapters.claude_code.detect import detect_claude
from scope.adapters.claude_code.status import claude_status_rows
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

# https://code.claude.com/docs/en/hooks
DOC_URL = "https://code.claude.com/docs/en/hooks"


class ClaudeCodeAdapter:
    id = AdapterId.CLAUDE_CODE
    doc_url = DOC_URL

    def detect(self, paths: ScopePaths) -> DetectResult:
        layout = detect_claude(paths)
        return DetectResult(
            adapter=self.id,
            present=layout.present,
            config_dir=layout.user_dir if layout.present else None,
            detail=(
                f"{layout.user_dir}; cli={'yes' if layout.cli_path else 'no'}"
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
        return apply_claude_profile(
            paths,
            profile,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            create_config_dir=create_config_dir,
            workspace=project or Path.cwd(),
        )

    def status_rows(self, paths: ScopePaths):
        return claude_status_rows(paths)

    def rollback(self, paths: ScopePaths, *, force: bool = False) -> RollbackResult:
        return rollback_claude(paths, force=force)
