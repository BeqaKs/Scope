"""Honest Gemini CLI status rows."""

from __future__ import annotations

from scope.adapters.base import StatusRow
from scope.adapters.file_hook_status import file_hook_status_rows
from scope.adapters.gemini_cli.apply import DISPLAY_NAME, SPEC
from scope.adapters.gemini_cli.detect import detect_gemini
from scope.config.paths import ScopePaths


def gemini_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_gemini(paths)
    return file_hook_status_rows(
        paths,
        SPEC,
        display_name=DISPLAY_NAME,
        cli_name="gemini",
        setup_name="gemini",
        present=layout.present,
        location=str(layout.user_dir),
        cli_path=str(layout.cli_path) if layout.cli_path else None,
        hook_detail=(
            "BeforeTool in ~/.gemini/settings.json (decision deny, exit 0); "
            "configured-unverified until a live Gemini session confirms"
        ),
    )
