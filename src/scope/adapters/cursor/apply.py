"""Apply / uninstall Cursor profile changes with mandatory backup first."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from scope.activity.recorder import ActivityRecorder
from scope.adapters.backup import create_backup, restore_backup
from scope.adapters.cursor.detect import CursorLayout, detect_cursor
from scope.adapters.cursor.hooks_merge import SCOPE_HOOK_EVENTS, merge_hooks, write_json as write_hooks
from scope.adapters.cursor.permissions_merge import merge_permissions, write_json as write_perms
from scope.adapters.cursor.sandbox_merge import merge_sandbox, write_json as write_sandbox
from scope.config.manifest import (
    clear_manifest,
    load_last_applied_hashes,
    record_hooks_events,
    record_permissions_keys,
    record_sandbox_keys,
    save_last_applied_hashes,
    strip_embedded_scope_markers,
)
from scope.config.paths import ScopePaths
from scope.config.profiles import Profile, ProfileName, get_profile
from scope.config.state import ScopeState, clear_state, load_state, save_state
from scope.core.models import EvidenceKind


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
    marker = paths.hooks_dir / "scope-cursor-guard.marker"
    marker.write_text("scope-cursor-guard\n", encoding="utf-8")
    return dest


def _install_guard_launcher(
    paths: ScopePaths,
    profile: Profile,
    *,
    wrap_shell: bool = False,
) -> Path:
    """Stable hook entrypoint — never point hooks.json at a temp venv python."""
    import shlex

    from scope.adapters.cursor.wrap_shell import resolve_stable_python, scope_pythonpath

    _install_guard_script(paths)
    python = resolve_stable_python()
    py_path = scope_pythonpath()
    launcher = paths.hooks_dir / "run_cursor_guard"
    wrap_export = "export SCOPE_WRAP=1\n" if wrap_shell else ""
    script = (
        "#!/bin/sh\n"
        "# Scope Cursor hook launcher — stable interpreter (not a temp venv).\n"
        f"export SCOPE_PROFILE={shlex.quote(profile.name.value)}\n"
        f"export SCOPE_HOME={shlex.quote(str(paths.scope_home))}\n"
        f"{wrap_export}"
        f"export PYTHONPATH={shlex.quote(py_path)}"
        "${PYTHONPATH:+:$PYTHONPATH}\n"
        f"exec {shlex.quote(str(python))} "
        f"{shlex.quote(str(paths.hooks_dir / 'cursor_guard.py'))} \"$@\"\n"
    )
    launcher.write_text(script, encoding="utf-8")
    launcher.chmod(0o755)
    local_bin = paths.home / ".local" / "bin"
    try:
        local_bin.mkdir(parents=True, exist_ok=True)
        link = local_bin / "scope-cursor-guard"
        if link.is_symlink() or link.exists():
            try:
                link.unlink()
            except OSError:
                pass
        link.symlink_to(launcher)
    except OSError:
        pass
    return launcher


def _guard_command(
    paths: ScopePaths,
    profile: Profile,
    *,
    wrap_shell: bool = False,
) -> str:
    """hooks.json command — stable launcher path only (D024)."""
    launcher = _install_guard_launcher(paths, profile, wrap_shell=wrap_shell)
    return str(launcher)


def _sources_for_backup(layout: CursorLayout) -> list[Path]:
    return [
        layout.user_dir / "hooks.json",
        layout.user_dir / "sandbox.json",
        layout.user_dir / "permissions.json",
    ]


def _migrate_embedded_markers(layout: CursorLayout, paths: ScopePaths) -> list[str]:
    """On setup/apply: strip legacy _scopeManaged* from Cursor files into side manifest."""
    migrated: list[str] = []
    sandbox_path = layout.user_dir / "sandbox.json"
    if sandbox_path.is_file():
        try:
            doc = json.loads(sandbox_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            doc = None
        if isinstance(doc, dict) and ("_scopeManaged" in doc or "_scopeManagedKeys" in doc):
            cleaned, keys = strip_embedded_scope_markers(doc)
            if cleaned is not None:
                write_sandbox(sandbox_path, cleaned)
                if keys:
                    record_sandbox_keys(paths, keys)
                migrated.append(str(sandbox_path))
    perms_path = layout.user_dir / "permissions.json"
    if perms_path.is_file():
        try:
            doc = json.loads(perms_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            doc = None
        if isinstance(doc, dict) and ("_scopeManaged" in doc or "_scopeManagedKeys" in doc):
            cleaned, keys = strip_embedded_scope_markers(doc)
            if cleaned is not None:
                write_perms(perms_path, cleaned)
                if keys:
                    record_permissions_keys(paths, keys)
                migrated.append(str(perms_path))
    return migrated


def apply_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    project_dir: Path | None = None,
    create_cursor_dir: bool = True,
    wrap_shell: bool | None = None,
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

    prior = load_state(paths)
    wrap = (
        bool(wrap_shell)
        if wrap_shell is not None
        else bool(prior.wrap_shell_via_scope_run if prior else False)
    )

    backup = create_backup(
        paths,
        _sources_for_backup(layout),
        meta={"profile": profile.name.value, "adapter": "cursor", "wrap_shell": wrap},
    )

    _migrate_embedded_markers(layout, paths)

    guard_path = _install_guard_script(paths)
    guard_cmd = _guard_command(paths, profile, wrap_shell=wrap)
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
    record_hooks_events(paths, list(SCOPE_HOOK_EVENTS))
    wrote.append(str(hooks_path))

    sandbox_path = layout.user_dir / "sandbox.json"
    existing_sandbox = layout.read_json("sandbox.json")
    if existing_sandbox is not None and not isinstance(existing_sandbox, dict):
        raise ValueError("sandbox.json must be a JSON object")
    merged_sandbox, sandbox_keys = merge_sandbox(
        existing_sandbox if isinstance(existing_sandbox, dict) else None,
        profile.sandbox,
    )
    write_sandbox(sandbox_path, merged_sandbox)
    record_sandbox_keys(paths, sandbox_keys)
    wrote.append(str(sandbox_path))

    perms_path = layout.user_dir / "permissions.json"
    existing_perms = layout.read_json("permissions.json")
    if existing_perms is not None and not isinstance(existing_perms, dict):
        raise ValueError("permissions.json must be a JSON object")
    merged_perms, perm_keys = merge_permissions(
        existing_perms if isinstance(existing_perms, dict) else None,
        terminal_allowlist_extra=profile.terminal_allowlist_extra,
    )
    if merged_perms is not None:
        write_perms(perms_path, merged_perms)
        if perm_keys:
            record_permissions_keys(paths, perm_keys)
        wrote.append(str(perms_path))

    original_id = (
        prior.original_backup_id if prior and prior.original_backup_id else backup.backup_id
    )
    state = ScopeState(
        adapter="cursor",
        profile=profile.name,
        backup_id=backup.backup_id,
        original_backup_id=original_id,
        project_cursor_dir=None,  # D011: user-level only
        wrap_shell_via_scope_run=wrap,
        notes=[
            "Phase 2: hook→policy fail-closed; OS wrap via `scope run` / `scope verify`.",
            "Managed Cursor keys tracked in ~/.scope/managed/ (no _scopeManaged in Cursor files).",
            "Strict beforeShellExecution ask is configured-unverified (D015).",
            "D017: wrap_shell_via_scope_run is opt-in; probe-gated in status/doctor.",
        ],
    )
    state.touch_installed()
    save_state(paths, state)

    hashes: dict[str, str] = {}
    for path_str in wrote:
        p = Path(path_str)
        if p.is_file():
            hashes[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    save_last_applied_hashes(paths, hashes)

    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        "apply_profile",
        evidence=EvidenceKind.OBSERVED,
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
    state = load_state(paths)
    restored: list[str] = []
    if restore and state:
        bid = state.original_backup_id or state.backup_id
        if bid:
            backup_dir = paths.backups_dir / bid
            if backup_dir.is_dir():
                restored = restore_backup(backup_dir)
                restored.extend(_cleanup_files_created_after_backup(paths, backup_dir))
                # Migrate any restored legacy markers out of Cursor files.
                _migrate_embedded_markers(detect_cursor(paths), paths)
    clear_manifest(paths)
    clear_state(paths)
    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        "uninstall",
        evidence=EvidenceKind.OBSERVED,
        restored=restored,
        restore=restore,
    )
    return restored


class RollbackConflictError(RuntimeError):
    """Cursor config changed after Scope's last apply; refusing silent clobber."""


def detect_rollback_conflicts(paths: ScopePaths) -> list[str]:
    """Return Cursor filenames that differ from Scope's last applied hashes."""
    expected = load_last_applied_hashes(paths)
    if not expected:
        return []
    layout = detect_cursor(paths)
    conflicts: list[str] = []
    for name, digest in expected.items():
        path = layout.user_dir / name
        if not path.is_file():
            conflicts.append(name)
            continue
        current = hashlib.sha256(path.read_bytes()).hexdigest()
        if current != digest:
            conflicts.append(name)
    return conflicts


def rollback_to_original(paths: ScopePaths, *, force: bool = False) -> list[str]:
    state = load_state(paths)
    if not state:
        raise FileNotFoundError("No Scope install state; nothing to roll back.")
    bid = state.original_backup_id or state.backup_id
    if not bid:
        raise FileNotFoundError("No backup id recorded in Scope state.")
    backup_dir = paths.backups_dir / bid
    if not backup_dir.is_dir():
        raise FileNotFoundError(f"Backup not found: {backup_dir}")
    conflicts = detect_rollback_conflicts(paths)
    if conflicts and not force:
        raise RollbackConflictError(
            "Cursor config changed after Scope's last apply "
            f"({', '.join(conflicts)}). Re-run with --force to discard those edits, "
            "or manually reconcile before rollback."
        )
    restored = restore_backup(backup_dir)
    restored.extend(_cleanup_files_created_after_backup(paths, backup_dir))
    _migrate_embedded_markers(detect_cursor(paths), paths)
    clear_manifest(paths)
    clear_state(paths)
    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        "rollback",
        evidence=EvidenceKind.OBSERVED,
        backup_id=bid,
        restored=restored,
        force=force,
        conflicts=conflicts,
    )
    return restored
