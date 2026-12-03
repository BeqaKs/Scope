"""Honest Devin Local status rows."""

from __future__ import annotations

from scope.adapters.base import StatusRow
from scope.adapters.devin.apply import DISPLAY_NAME, SPEC
from scope.adapters.devin.detect import detect_devin
from scope.adapters.file_hook_status import file_hook_status_rows
from scope.config.paths import ScopePaths


def devin_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_devin(paths)
    return file_hook_status_rows(
        paths,
        SPEC,
        display_name=DISPLAY_NAME,
        cli_name="devin",
        setup_name="devin",
        present=layout.present,
        location=str(layout.user_dir),
        cli_path=str(layout.cli_path) if layout.cli_path else None,
        hook_detail=(
            "PreToolUse in ~/.config/devin/config.json (exit 2 / decision block); "
            "configured-unverified until a live Devin session confirms"
        ),
    )
