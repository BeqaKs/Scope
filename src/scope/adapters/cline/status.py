"""Honest Cline status rows."""

from __future__ import annotations

from scope.adapters.base import StatusRow
from scope.adapters.cline.apply import DISPLAY_NAME, SPEC
from scope.adapters.cline.detect import detect_cline
from scope.adapters.file_hook_status import file_hook_status_rows
from scope.config.paths import ScopePaths
from scope.core.labels import CoverageLabel


def cline_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_cline(paths)
    return file_hook_status_rows(
        paths,
        SPEC,
        display_name=DISPLAY_NAME,
        cli_name="cline",
        setup_name="cline",
        present=layout.present,
        location=str(layout.user_dir),
        cli_path=str(layout.cli_path) if layout.cli_path else None,
        hook_detail=(
            "~/.cline/hooks/PreToolUse.sh (CLI; cancel/errorMessage); "
            "hooks are off in --yolo; configured-unverified until a live Cline run confirms"
        ),
        extra=[
            StatusRow(
                capability="Cline VS Code extension hooks",
                agent=CoverageLabel.ADVISORY,
                hook=CoverageLabel.UNSUPPORTED,
                os_enforced=CoverageLabel.UNSUPPORTED,
                detail=(
                    "Needs .clinerules/hooks/PreToolUse (scope setup --adapter cline "
                    "--project <dir>) and 'Enable Hooks' in Cline feature settings"
                ),
                adapter=SPEC.adapter,
            )
        ],
    )
