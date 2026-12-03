"""Apply / rollback / uninstall Gemini CLI BeforeTool hooks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope.adapters.base import AdapterId, ApplyResult, RollbackResult
from scope.adapters.file_hook import (
    FileHookSpec,
    HookTarget,
    apply_file_hook,
    rollback_file_hook,
    uninstall_file_hook,
)
from scope.adapters.gemini_cli.detect import detect_gemini
from scope.adapters.gemini_cli.merge import extract_commands, render_settings, strip
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

DISPLAY_NAME = "Gemini CLI"


def _default_files(paths: ScopePaths) -> list[Path]:
    return [detect_gemini(paths).settings_path]


def _probe_payload(workspace: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "run_shell_command",
        "tool_input": {"command": "echo hi"},
        "cwd": str(workspace),
    }


SPEC = FileHookSpec(
    adapter=AdapterId.GEMINI_CLI,
    launcher_name="run_gemini_guard",
    guard_module="scope.adapters.gemini_cli.guard",
    comment="Scope Gemini CLI hook",
    default_files=_default_files,
    strip=strip,
    extract_commands=extract_commands,
    probe_payload=_probe_payload,
)


def apply_gemini_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    wrap_shell: bool | None = None,
    rebuild_runtime: bool = False,
    create_config_dir: bool = True,
    project: Path | None = None,
) -> ApplyResult:
    layout = detect_gemini(paths)
    notes = [
        "Gemini CLI BeforeTool → Scope policy (decision deny on exit 0); "
        "allow stays empty so Gemini's own approvals still apply.",
        "Restart running Gemini CLI sessions so they reload ~/.gemini/settings.json.",
    ]
    return apply_file_hook(
        paths,
        SPEC,
        profile_name,
        user_dir=layout.user_dir,
        targets=[HookTarget(layout.settings_path, render_settings)],
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        create_config_dir=create_config_dir,
        workspace=project or Path.cwd(),
        notes=notes,
        display_name=DISPLAY_NAME,
    )


def rollback_gemini(paths: ScopePaths, *, force: bool = False) -> RollbackResult:
    return rollback_file_hook(paths, SPEC, force=force, display_name=DISPLAY_NAME)


def uninstall_gemini(paths: ScopePaths, *, restore: bool = True) -> list[str]:
    return uninstall_file_hook(paths, SPEC, restore=restore, display_name=DISPLAY_NAME)
