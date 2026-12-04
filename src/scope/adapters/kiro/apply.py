"""Apply / rollback / uninstall Kiro PreToolUse hooks."""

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
from scope.adapters.kiro.detect import detect_kiro
from scope.adapters.kiro.merge import extract_commands, render_hooks_file, strip
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName
from scope.hardening.managed_files import MANAGED_READONLY_MODE

DISPLAY_NAME = "Kiro"


def _default_files(paths: ScopePaths) -> list[Path]:
    return [detect_kiro(paths).hooks_path]


def _probe_payload(workspace: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "execute_bash",
        "tool_input": {"command": "echo hi"},
        "cwd": str(workspace),
    }


SPEC = FileHookSpec(
    adapter=AdapterId.KIRO,
    launcher_name="run_kiro_guard",
    guard_module="scope.adapters.kiro.guard",
    comment="Scope Kiro hook",
    default_files=_default_files,
    strip=strip,
    extract_commands=extract_commands,
    probe_payload=_probe_payload,
)


def apply_kiro_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    wrap_shell: bool | None = None,
    rebuild_runtime: bool = False,
    create_config_dir: bool = True,
    project: Path | None = None,
) -> ApplyResult:
    layout = detect_kiro(paths)
    notes = [
        "Kiro PreToolUse → Scope policy (non-zero exit blocks; deny uses exit 2). "
        "Allow is empty stdout, exit 0 (stdout would become agent context).",
        "~/.kiro/hooks global hooks need Kiro CLI V3 / IDE 1.0 or newer.",
    ]
    return apply_file_hook(
        paths,
        SPEC,
        profile_name,
        user_dir=layout.user_dir,
        targets=[HookTarget(layout.hooks_path, render_hooks_file, mode=MANAGED_READONLY_MODE)],
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        create_config_dir=create_config_dir,
        workspace=project or Path.cwd(),
        notes=notes,
        display_name=DISPLAY_NAME,
    )


def rollback_kiro(paths: ScopePaths, *, force: bool = False) -> RollbackResult:
    return rollback_file_hook(paths, SPEC, force=force, display_name=DISPLAY_NAME)


def uninstall_kiro(paths: ScopePaths, *, restore: bool = True) -> list[str]:
    return uninstall_file_hook(paths, SPEC, restore=restore, display_name=DISPLAY_NAME)
