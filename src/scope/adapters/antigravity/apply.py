"""Apply / rollback / uninstall Antigravity CLI PreToolUse hooks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope.adapters.antigravity.detect import detect_antigravity
from scope.adapters.antigravity.merge import extract_commands, render_hooks, strip
from scope.adapters.base import AdapterId, ApplyResult, RollbackResult
from scope.adapters.file_hook import (
    FileHookSpec,
    HookTarget,
    apply_file_hook,
    rollback_file_hook,
    uninstall_file_hook,
)
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

DISPLAY_NAME = "Antigravity CLI"


def _default_files(paths: ScopePaths) -> list[Path]:
    return [detect_antigravity(paths).hooks_path]


def _probe_payload(workspace: Path) -> dict[str, Any]:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "scope-probe",
            "name": "run_command",
            "args": {"CommandLine": "echo hi", "WaitMsBeforeAsync": 1000},
        },
        "cwd": str(workspace),
        "workspacePaths": [str(workspace)],
    }


SPEC = FileHookSpec(
    adapter=AdapterId.ANTIGRAVITY,
    launcher_name="run_antigravity_guard",
    guard_module="scope.adapters.antigravity.guard",
    comment="Scope Antigravity CLI hook",
    default_files=_default_files,
    strip=strip,
    extract_commands=extract_commands,
    probe_payload=_probe_payload,
    probe_requires_json=False,
)


def apply_antigravity_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    wrap_shell: bool | None = None,
    rebuild_runtime: bool = False,
    create_config_dir: bool = True,
    project: Path | None = None,
) -> ApplyResult:
    layout = detect_antigravity(paths)
    notes = [
        "Antigravity PreToolUse → Scope policy "
        '({"decision":"deny"} on exit 0); allow stays empty so agy permissions still apply.',
        "User/workspace hooks fail open on hook crashes — Scope's launcher still "
        "fails closed internally. Restart agy so it reloads ~/.gemini/config/hooks.json.",
        "In agy, /hooks shows loaded hooks (scope-guard).",
    ]
    return apply_file_hook(
        paths,
        SPEC,
        profile_name,
        user_dir=layout.config_dir,
        targets=[HookTarget(layout.hooks_path, render_hooks)],
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        create_config_dir=create_config_dir,
        workspace=project or Path.cwd(),
        notes=notes,
        display_name=DISPLAY_NAME,
    )


def rollback_antigravity(paths: ScopePaths, *, force: bool = False) -> RollbackResult:
    return rollback_file_hook(paths, SPEC, force=force, display_name=DISPLAY_NAME)


def uninstall_antigravity(paths: ScopePaths, *, restore: bool = True) -> list[str]:
    return uninstall_file_hook(paths, SPEC, restore=restore, display_name=DISPLAY_NAME)
