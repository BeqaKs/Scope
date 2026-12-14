"""Honest Antigravity CLI status rows."""

from __future__ import annotations

from scope.adapters.antigravity.apply import DISPLAY_NAME, SPEC
from scope.adapters.antigravity.detect import detect_antigravity
from scope.adapters.base import StatusRow
from scope.adapters.file_hook_status import file_hook_status_rows
from scope.config.paths import ScopePaths


def antigravity_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_antigravity(paths)
    return file_hook_status_rows(
        paths,
        SPEC,
        display_name=DISPLAY_NAME,
        cli_name="agy",
        setup_name="antigravity",
        present=layout.present,
        location=str(layout.app_data_dir),
        cli_path=str(layout.cli_path) if layout.cli_path else None,
        hook_detail=(
            "PreToolUse in ~/.gemini/config/hooks.json (decision deny, exit 0); "
            "configured-unverified until a live agy session confirms; "
            "vendor user hooks fail open on crash — Scope still fails closed inside the launcher"
        ),
    )
