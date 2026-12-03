"""Honest Kiro status rows."""

from __future__ import annotations

from scope.adapters.base import StatusRow
from scope.adapters.file_hook_status import file_hook_status_rows
from scope.adapters.kiro.apply import DISPLAY_NAME, SPEC
from scope.adapters.kiro.detect import detect_kiro
from scope.config.paths import ScopePaths


def kiro_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_kiro(paths)
    return file_hook_status_rows(
        paths,
        SPEC,
        display_name=DISPLAY_NAME,
        cli_name="kiro",
        setup_name="kiro",
        present=layout.present,
        location=str(layout.user_dir),
        cli_path=str(layout.cli_path) if layout.cli_path else None,
        hook_detail=(
            "PreToolUse in ~/.kiro/hooks/scope-guard.json (exit 2 blocks); "
            "configured-unverified until a live Kiro session confirms"
        ),
    )
