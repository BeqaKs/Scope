"""Codex AgentAdapter — wraps existing detect/apply/status/rollback."""

from __future__ import annotations

from pathlib import Path

from scope.adapters.base import (
    AdapterId,
    ApplyResult,
    DetectResult,
    RollbackResult,
)
from scope.adapters.codex.apply import apply_codex_profile, rollback_codex
from scope.adapters.codex.detect import detect_codex
from scope.adapters.codex.status import codex_status_rows
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

# https://learn.chatgpt.com/docs/hooks
DOC_URL = "https://learn.chatgpt.com/docs/hooks"


class CodexAdapter:
    id = AdapterId.CODEX
    doc_url = DOC_URL

    def detect(self, paths: ScopePaths) -> DetectResult:
        layout = detect_codex(paths)
        return DetectResult(
            adapter=self.id,
            present=layout.present,
            config_dir=layout.user_dir if layout.present else None,
            detail=(
                f"{layout.user_dir}; cli={'yes' if layout.has_cli else 'no'}; "
                f"app={'yes' if layout.has_app else 'no'}"
            ),
            extras={"has_cli": layout.has_cli, "has_app": layout.has_app},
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
        trust_codex_hooks: bool = False,
    ) -> ApplyResult:
        return apply_codex_profile(
            paths,
            profile,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            create_config_dir=create_config_dir,
            trust_codex_hooks=trust_codex_hooks,
        )

    def status_rows(self, paths: ScopePaths):
        return codex_status_rows(paths)

    def rollback(self, paths: ScopePaths, *, force: bool = False) -> RollbackResult:
        return rollback_codex(paths, force=force)
