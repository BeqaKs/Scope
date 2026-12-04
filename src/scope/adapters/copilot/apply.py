"""Apply / rollback / uninstall GitHub Copilot preToolUse hooks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scope.adapters.base import AdapterId, ApplyResult, RollbackResult
from scope.adapters.copilot.detect import detect_copilot
from scope.adapters.copilot.merge import extract_commands, render_hooks_file, strip
from scope.adapters.file_hook import (
    FileHookSpec,
    HookTarget,
    apply_file_hook,
    rollback_file_hook,
    uninstall_file_hook,
)
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName
from scope.hardening.managed_files import MANAGED_READONLY_MODE

DISPLAY_NAME = "GitHub Copilot"


def _default_files(paths: ScopePaths) -> list[Path]:
    return [detect_copilot(paths).hooks_path]


def _probe_payload(workspace: Path) -> dict[str, Any]:
    return {
        "sessionId": "scope-probe",
        "timestamp": 0,
        "cwd": str(workspace),
        "toolName": "bash",
        "toolArgs": json.dumps({"command": "echo hi"}),
    }


SPEC = FileHookSpec(
    adapter=AdapterId.COPILOT,
    launcher_name="run_copilot_guard",
    guard_module="scope.adapters.copilot.guard",
    comment="Scope GitHub Copilot hook",
    default_files=_default_files,
    strip=strip,
    extract_commands=extract_commands,
    probe_payload=_probe_payload,
)


def apply_copilot_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    wrap_shell: bool | None = None,
    rebuild_runtime: bool = False,
    create_config_dir: bool = True,
    project: Path | None = None,
) -> ApplyResult:
    layout = detect_copilot(paths)
    notes = [
        "Copilot CLI preToolUse → Scope policy (permissionDecision deny, exit 2); "
        "allow stays empty so Copilot's own permission flow still applies.",
        "Hook timeouts are fail-open in Copilot; Scope's own guard timeout (8s) denies first.",
        "Hooks load from ~/.copilot/hooks (COPILOT_HOME is not honored by this setup).",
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


def rollback_copilot(paths: ScopePaths, *, force: bool = False) -> RollbackResult:
    return rollback_file_hook(paths, SPEC, force=force, display_name=DISPLAY_NAME)


def uninstall_copilot(paths: ScopePaths, *, restore: bool = True) -> list[str]:
    return uninstall_file_hook(paths, SPEC, restore=restore, display_name=DISPLAY_NAME)
