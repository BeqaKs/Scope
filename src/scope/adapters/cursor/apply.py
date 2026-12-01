"""Apply / uninstall Cursor profile changes with mandatory backup first."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from scope.activity.recorder import ActivityRecorder
from scope.adapters.backup import create_backup, restore_backup
from scope.adapters.cursor.detect import CursorLayout, detect_cursor
from scope.adapters.cursor.hooks_merge import merge_hooks, write_json as write_hooks
from scope.adapters.cursor.permissions_merge import merge_permissions, write_json as write_perms
from scope.adapters.cursor.sandbox_merge import merge_sandbox, write_json as write_sandbox
from scope.config.paths import ScopePaths
from scope.config.profiles import Profile, ProfileName, get_profile
from scope.config.state import ScopeState, clear_state, load_state, save_state


@dataclass(frozen=True)
class ApplyResult:
    profile: ProfileName
    backup_id: str
    wrote: list[str]
    created_cursor_dir: bool


def _install_guard_script(paths: ScopePaths) -> Path:
    paths.ensure()
    dest = paths.hooks_dir / "cursor_guard.py"
    src = Path(__file__).with_name("guard.py")
    shutil.copy2(src, dest)
    # Marker file name used by hooks_merge detection
    marker = paths.hooks_dir / "scope-cursor-guard.marker"
    marker.write_text("scope-cursor-guard\n", encoding="utf-8")
    return dest


def _guard_command(paths: ScopePaths, profile: Profile) -> str:
    import shlex

    guard = paths.hooks_dir / "cursor_guard.py"
    # Cursor runs hook commands via shell; export profile env then run python.
    markers = json.dumps(profile.sensitive_markers)
    destructive = "1" if profile.block_destructive_shell else "0"
    prefer_ask = "1" if profile.prefer_ask_for_unknown_shell else "0"
    return (
        f"SCOPE_PROFILE_MARKERS={shlex.quote(markers)} "
        f"SCOPE_BLOCK_DESTRUCTIVE={destructive} "
        f"SCOPE_PREFER_ASK={prefer_ask} "
        f"python3 {shlex.quote(str(guard))}"
    )


def _sources_for_backup(layout: CursorLayout) -> list[Path]:
    sources = [
        layout.user_dir / "hooks.json",
        layout.user_dir / "sandbox.json",
        layout.user_dir / "permissions.json",
    ]
    return sources


def apply_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    project_dir: Path | None = None,
    create_cursor_dir: bool = True,
) -> ApplyResult:
    profile = get_profile(profile_name)
    layout = detect_cursor(paths, project_dir=project_dir)
    created = False
    if not layout.user_dir.exists():
        if not create_cursor_dir:
            raise FileNotFoundError(
                f"Cursor config directory not found: {layout.user_dir}. "
                "Install/open Cursor once, or pass --create-cursor-dir."
            )
        layout.user_dir.mkdir(parents=True, exist_ok=True)
        created = True

    # ALWAYS backup before write — including empty/missing files snapshot via manifest.
    backup = create_backup(
        paths,
        _sources_for_backup(layout),
        meta={"profile": profile.name.value, "adapter": "cursor"},
    )

    guard_path = _install_guard_script(paths)
    guard_cmd = _guard_command(paths, profile)

    wrote: list[str] = []

    hooks_path = layout.user_dir / "hooks.json"
    existing_hooks = layout.read_json("hooks.json")
    if existing_hooks is not None and not isinstance(existing_hooks, dict):
        raise ValueError("hooks.json must be a JSON object")
    merged_hooks = merge_hooks(
        existing_hooks if isinstance(existing_hooks, dict) else None,
        guard_command=guard_cmd,
        fail_closed=True,
    )
    write_hooks(hooks_path, merged_hooks)
    wrote.append(str(hooks_path))

    sandbox_path = layout.user_dir / "sandbox.json"
    existing_sandbox = layout.read_json("sandbox.json")
    if existing_sandbox is not None and not isinstance(existing_sandbox, dict):
        raise ValueError("sandbox.json must be a JSON object")
    merged_sandbox = merge_sandbox(
        existing_sandbox if isinstance(existing_sandbox, dict) else None,
        profile.sandbox,
    )
    write_sandbox(sandbox_path, merged_sandbox)
    wrote.append(str(sandbox_path))

    perms_path = layout.user_dir / "permissions.json"
    existing_perms = layout.read_json("permissions.json")
    if existing_perms is not None and not isinstance(existing_perms, dict):
        raise ValueError("permissions.json must be a JSON object")
    merged_perms = merge_permissions(
        existing_perms if isinstance(existing_perms, dict) else None,
        terminal_allowlist_extra=profile.terminal_allowlist_extra,
    )
    if merged_perms is not None:
        write_perms(perms_path, merged_perms)
        wrote.append(str(perms_path))

    prior = load_state(paths)
    original_id = (
        prior.original_backup_id
        if prior and prior.original_backup_id
        else backup.backup_id
    )
    state = ScopeState(
        adapter="cursor",
        profile=profile.name,
        backup_id=backup.backup_id,
        original_backup_id=original_id,
        project_cursor_dir=str(layout.project_dir) if layout.project_dir else None,
        notes=[
            "Phase 1 configures Cursor hooks/sandbox only.",
            "OS enforcement remains separate (PoC Seatbelt/Landlock).",
            "Login-shell rc files may be denied under Seatbelt wraps (see ~/.profile note).",
        ],
    )
    state.touch_installed()
    save_state(paths, state)

    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        "apply_profile",
        profile=profile.name.value,
        backup_id=backup.backup_id,
        wrote=wrote,
        guard=str(guard_path),
    )
    return ApplyResult(
        profile=profile.name,
        backup_id=backup.backup_id,
        wrote=wrote,
        created_cursor_dir=created,
    )


def _cleanup_files_created_after_backup(paths: ScopePaths, backup_dir: Path) -> list[str]:
    """Remove Cursor files Scope created that were absent from the backup snapshot."""
    import json

    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    backed = {entry["source"] for entry in manifest.get("files", [])}
    removed: list[str] = []
    layout = detect_cursor(paths)
    for name in ("hooks.json", "sandbox.json", "permissions.json"):
        path = layout.user_dir / name
        if path.is_file() and str(path) not in backed:
            path.unlink()
            removed.append(str(path))
    return removed


def uninstall_cursor(paths: ScopePaths, *, restore: bool = True) -> list[str]:
    """Restore the original pre-Scope backup when available; clear Scope state."""
    state = load_state(paths)
    restored: list[str] = []
    if restore and state:
        bid = state.original_backup_id or state.backup_id
        if bid:
            backup_dir = paths.backups_dir / bid
            if backup_dir.is_dir():
                restored = restore_backup(backup_dir)
                restored.extend(_cleanup_files_created_after_backup(paths, backup_dir))
    clear_state(paths)
    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        "uninstall",
        restored=restored,
        restore=restore,
    )
    return restored


def rollback_to_original(paths: ScopePaths) -> list[str]:
    """Restore original Cursor config from the first Scope backup."""
    state = load_state(paths)
    if not state:
        raise FileNotFoundError("No Scope install state; nothing to roll back.")
    bid = state.original_backup_id or state.backup_id
    if not bid:
        raise FileNotFoundError("No backup id recorded in Scope state.")
    backup_dir = paths.backups_dir / bid
    if not backup_dir.is_dir():
        raise FileNotFoundError(f"Backup not found: {backup_dir}")
    restored = restore_backup(backup_dir)
    restored.extend(_cleanup_files_created_after_backup(paths, backup_dir))
    clear_state(paths)
    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        "rollback",
        backup_id=bid,
        restored=restored,
    )
    return restored
