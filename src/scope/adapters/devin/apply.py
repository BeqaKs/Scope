"""Apply / rollback / uninstall Devin Local hooks (user config + optional project file)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope.adapters.base import AdapterId, ApplyResult, RollbackResult
from scope.adapters.devin.detect import detect_devin, project_hooks_path
from scope.adapters.devin.merge import extract_commands, render_config, render_hooks_file, strip
from scope.adapters.file_hook import (
    FileHookSpec,
    HookTarget,
    apply_file_hook,
    rollback_file_hook,
    uninstall_file_hook,
)
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

DISPLAY_NAME = "Devin Local"


def _default_files(paths: ScopePaths) -> list[Path]:
    return [detect_devin(paths).config_path]


def _probe_payload(workspace: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "exec",
        "tool_input": {"command": "echo hi"},
        "cwd": str(workspace),
    }


SPEC = FileHookSpec(
    adapter=AdapterId.DEVIN,
    launcher_name="run_devin_guard",
    guard_module="scope.adapters.devin.guard",
    comment="Scope Devin Local hook",
    default_files=_default_files,
    strip=strip,
    extract_commands=extract_commands,
    probe_payload=_probe_payload,
)


def apply_devin_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    wrap_shell: bool | None = None,
    rebuild_runtime: bool = False,
    create_config_dir: bool = True,
    project: Path | None = None,
) -> ApplyResult:
    layout = detect_devin(paths)
    targets = [HookTarget(layout.config_path, render_config)]
    notes = [
        "Devin Local PreToolUse → Scope policy (exit 2 / decision block); "
        "allow stays empty so Devin's own permissions still apply.",
        "Devin also loads ~/.claude/settings.json hooks when read_config_from.claude is on.",
    ]
    if project is not None:
        targets.append(HookTarget(project_hooks_path(project), render_hooks_file))
        notes.append(f"Project hooks file: {project_hooks_path(project)}")
    return apply_file_hook(
        paths,
        SPEC,
        profile_name,
        user_dir=layout.user_dir,
        targets=targets,
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        create_config_dir=create_config_dir,
        workspace=project or Path.cwd(),
        notes=notes,
        display_name=DISPLAY_NAME,
    )


def rollback_devin(paths: ScopePaths, *, force: bool = False) -> RollbackResult:
    return rollback_file_hook(paths, SPEC, force=force, display_name=DISPLAY_NAME)


def uninstall_devin(paths: ScopePaths, *, restore: bool = True) -> list[str]:
    return uninstall_file_hook(paths, SPEC, restore=restore, display_name=DISPLAY_NAME)
