"""Honest GitHub Copilot status rows."""

from __future__ import annotations

from scope.adapters.base import StatusRow
from scope.adapters.copilot.apply import DISPLAY_NAME, SPEC
from scope.adapters.copilot.detect import detect_copilot
from scope.adapters.file_hook_status import file_hook_status_rows
from scope.config.paths import ScopePaths


def copilot_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_copilot(paths)
    return file_hook_status_rows(
        paths,
        SPEC,
        display_name=DISPLAY_NAME,
        cli_name="copilot",
        setup_name="copilot",
        present=layout.present,
        location=str(layout.user_dir),
        cli_path=str(layout.cli_path) if layout.cli_path else None,
        hook_detail=(
            "preToolUse in ~/.copilot/hooks/scope-guard.json (deny, exit 2); "
            "live-verified on macOS 2026-12-04 (CLI allow + launcher deny; "
            "see docs/VERIFICATION_LOG.md)"
        ),
        policy_hook_verified=True,
    )
