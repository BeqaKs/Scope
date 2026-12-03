"""Apply / rollback / uninstall Cline hooks (CLI global script + optional project script)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope.adapters.base import AdapterId, ApplyResult, RollbackResult
from scope.adapters.cline.detect import detect_cline, project_hook_script
from scope.adapters.cline.merge import (
    SCRIPT_MODE,
    extract_commands,
    is_foreign_script,
    render_shim,
    strip,
)
from scope.adapters.file_hook import (
    FileHookSpec,
    HookTarget,
    apply_file_hook,
    rollback_file_hook,
    uninstall_file_hook,
)
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName

DISPLAY_NAME = "Cline"


def _default_files(paths: ScopePaths) -> list[Path]:
    return [detect_cline(paths).cli_script]


def _probe_payload(workspace: Path) -> dict[str, Any]:
    return {
        "tool_call": {"name": "run_commands", "input": {"commands": ["echo hi"]}},
        "workspaceRoots": [str(workspace)],
    }


SPEC = FileHookSpec(
    adapter=AdapterId.CLINE,
    launcher_name="run_cline_guard",
    guard_module="scope.adapters.cline.guard",
    comment="Scope Cline hook",
    default_files=_default_files,
    strip=strip,
    extract_commands=extract_commands,
    probe_payload=_probe_payload,
    probe_requires_json=True,
)


def _target(path: Path) -> HookTarget:
    return HookTarget(path, render_shim, mode=SCRIPT_MODE, replaces_foreign=is_foreign_script)


def apply_cline_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    wrap_shell: bool | None = None,
    rebuild_runtime: bool = False,
    create_config_dir: bool = True,
    project: Path | None = None,
) -> ApplyResult:
    layout = detect_cline(paths)
    targets = [_target(layout.cli_script)]
    notes = [
        "Cline CLI: ~/.cline/hooks/PreToolUse.sh → Scope policy "
        "(cancel / errorMessage; hooks are disabled in `--yolo`).",
        "Cline VS Code extension: global hooks are not wired; "
        "pass --project to add .clinerules/hooks/PreToolUse and check "
        "'Enable Hooks' in Cline's feature settings.",
    ]
    if project is not None:
        script = project_hook_script(project)
        targets.append(_target(script))
        notes.append(f"Project hook script: {script}")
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


def rollback_cline(paths: ScopePaths, *, force: bool = False) -> RollbackResult:
    return rollback_file_hook(paths, SPEC, force=force, display_name=DISPLAY_NAME)


def uninstall_cline(paths: ScopePaths, *, restore: bool = True) -> list[str]:
    return uninstall_file_hook(paths, SPEC, restore=restore, display_name=DISPLAY_NAME)

