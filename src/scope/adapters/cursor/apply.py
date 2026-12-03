"""Apply / uninstall Cursor profile changes with mandatory backup first."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from scope.adapters.backup import create_backup, restore_backup
from scope.adapters.base import AdapterId
from scope.adapters.base import ApplyResult as SharedApplyResult
from scope.adapters.cursor.detect import CursorLayout, detect_cursor
from scope.adapters.cursor.hooks_merge import SCOPE_HOOK_EVENTS, merge_hooks
from scope.adapters.cursor.hooks_merge import write_json as write_hooks
from scope.adapters.cursor.permissions_merge import merge_permissions
from scope.adapters.cursor.permissions_merge import write_json as write_perms
from scope.adapters.cursor.sandbox_merge import merge_sandbox
from scope.adapters.cursor.sandbox_merge import write_json as write_sandbox
from scope.adapters.events import emit_adapter_event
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
from scope.config.state import ScopeState, clear_adapter_state, clear_state, load_state, save_state
from scope.core.models import EvidenceKind


class ApplyResult(SharedApplyResult):
    """Cursor apply result — same fields as shared, plus created_cursor_dir alias."""

    @property
    def created_cursor_dir(self) -> bool:
        return self.created_config_dir


def _install_guard_script(paths: ScopePaths) -> Path:
    """Legacy copy kept for doctor hash checks; runtime uses -m scope.adapters.cursor.guard."""
    paths.ensure()
    dest = paths.hooks_dir / "cursor_guard.py"
    src = Path(__file__).with_name("guard.py")
    shutil.copy2(src, dest)
    marker = paths.hooks_dir / "scope-cursor-guard.marker"
    marker.write_text("scope-cursor-guard\n", encoding="utf-8")
    return dest


def _guard_command(
    paths: ScopePaths,
    profile: Profile,
    *,
    wrap_shell: bool = False,
    workspace: Path | None = None,
    rebuild_runtime: bool = False,
) -> str:
    """Install ~/.scope/runtime + launcher; refuse if live hook check fails (D026)."""
    from scope.adapters.cursor.runtime import (
        RuntimeInstallError,
        probe_hook_live,
        remove_runtime,
        write_guard_launcher,
    )

    _install_guard_script(paths)
    try:
        from scope.adapters.cursor.runtime import safe_hook_command

        launcher = write_guard_launcher(
            paths,
            profile_name=profile.name.value,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
        )
        ws = workspace or Path.cwd()
        ok, detail, _ = probe_hook_live(
            paths, workspace=ws, command="echo hi", wrap_shell=wrap_shell
        )
        if not ok:
            remove_runtime(paths)
            raise RuntimeInstallError(f"hook live check failed before writing hooks.json: {detail}")
    except RuntimeInstallError:
        remove_runtime(paths)
        raise
    return safe_hook_command(launcher)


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
    rebuild_runtime: bool = False,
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
    prior_wrap = False
    if prior:
        crec = prior.record_for("cursor")
        prior_wrap = bool(
            crec.wrap_shell_via_scope_run
            if crec
            else prior.wrap_shell_via_scope_run
        )
    wrap = bool(wrap_shell) if wrap_shell is not None else prior_wrap

    backup = create_backup(
        paths,
        _sources_for_backup(layout),
        meta={"profile": profile.name.value, "adapter": "cursor", "wrap_shell": wrap},
    )

    _migrate_embedded_markers(layout, paths)

    from scope.adapters.cursor.runtime import RuntimeInstallError, remove_runtime

    wrote: list[str] = []
    try:
        # Runtime + live check BEFORE hooks.json (never install a broken hook).
        guard_cmd = _guard_command(
            paths,
            profile,
            wrap_shell=wrap,
            workspace=project_dir or Path.cwd(),
            rebuild_runtime=rebuild_runtime,
        )
        guard_path = paths.hooks_dir / "run_cursor_guard"
    except RuntimeInstallError as exc:
        remove_runtime(paths)
        raise RuntimeError(
            f"Scope hook runtime setup failed; hooks.json was NOT modified. {exc}"
        ) from exc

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

    # Post-write live check; auto-restore Cursor hooks on failure.
    from scope.adapters.cursor.runtime import probe_hook_live

    ok, detail, _ = probe_hook_live(
        paths,
        workspace=project_dir or Path.cwd(),
        command="echo hi",
        wrap_shell=wrap,
    )
    if not ok:
        restore_backup(paths.backups_dir / backup.backup_id)
        remove_runtime(paths)
        clear_manifest(paths)
        clear_state(paths)
        raise RuntimeError(
            f"Scope hook live check failed after writing hooks; restored backup. {detail}"
        )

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

    notes = [
        "Phase 2: hook→policy fail-closed; OS wrap via `scope run` / `scope verify`.",
        "Managed Cursor keys tracked in ~/.scope/managed/ (no _scopeManaged in Cursor files).",
        "Strict beforeShellExecution ask is configured-unverified (D015).",
        "D017: wrap_shell_via_scope_run is opt-in; probe-gated in status/doctor.",
    ]
    state = prior or ScopeState()
    state.profile = profile.name
    state.project_cursor_dir = None  # D011: user-level only
    state.notes = notes
    prior_cursor = state.record_for("cursor")
    original_id = (
        (prior_cursor.original_backup_id if prior_cursor else None)
        or (prior.original_backup_id if prior else None)
        or backup.backup_id
    )
    state.upsert_adapter(
        "cursor",
        backup_id=backup.backup_id,
        original_backup_id=original_id,
        wrap_shell=wrap,
        notes=notes,
    )
    save_state(paths, state)

    hashes: dict[str, str] = {}
    for path_str in wrote:
        p = Path(path_str)
        if p.is_file():
            hashes[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    save_last_applied_hashes(paths, hashes)

    emit_adapter_event(
        paths,
        "apply_profile",
        adapter=AdapterId.CURSOR,
        evidence=EvidenceKind.OBSERVED,
        profile=profile.name.value,
        backup_id=backup.backup_id,
        wrote=wrote,
        guard=str(guard_path),
    )
    from scope.hardening.alerts import clear_python_missing_alert
    from scope.hardening.integrity import record_integrity

    clear_python_missing_alert(paths)
    record_integrity(paths)
    return ApplyResult(
        adapter=AdapterId.CURSOR,
        profile=profile.name,
        backup_id=backup.backup_id,
        wrote=wrote,
        created_config_dir=created,
        notes=notes,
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
    from scope.adapters.cursor.runtime import (
        collect_registered_cursor_hook_paths,
        remove_runtime,
        write_allow_only_hook_stubs,
    )

    # Capture paths Cursor may still invoke *before* we tear down runtime/launchers.
    registered_hooks = collect_registered_cursor_hook_paths(paths)

    state = load_state(paths)
    restored: list[str] = []
    if restore and state:
        rec = state.record_for("cursor")
        bid = (
            (rec.original_backup_id or rec.backup_id)
            if rec
            else (state.original_backup_id or state.backup_id)
        )
        if bid:
            backup_dir = paths.backups_dir / bid
            if backup_dir.is_dir():
                restored = restore_backup(backup_dir)
                restored.extend(_cleanup_files_created_after_backup(paths, backup_dir))
                # Migrate any restored legacy markers out of Cursor files.
                _migrate_embedded_markers(detect_cursor(paths), paths)
    clear_manifest(paths)
    clear_adapter_state(paths, "cursor")
    # Only remove shared runtime when no other adapters remain.
    remaining = load_state(paths)
    if remaining is None:
        remove_runtime(paths)

    # D051: leave executable allow-only stubs so Cursor sessions do not fail closed
    # when hooks.json / Cursor Settings still point at ~/.scope/hooks/….
    # `scope init` / `scope setup` replaces these with the real guard launcher.
    write_allow_only_hook_stubs(registered_hooks)

    emit_adapter_event(
        paths,
        "uninstall",
        adapter=AdapterId.CURSOR,
        evidence=EvidenceKind.OBSERVED,
        restored=restored,
        restore=restore,
    )
    return restored


class RollbackConflictError(RuntimeError):
    """Cursor config changed after Scope's last apply; refusing silent clobber."""


_CURSOR_HASH_NAMES = frozenset({"hooks.json", "sandbox.json", "permissions.json"})


def detect_rollback_conflicts(paths: ScopePaths) -> list[str]:
    """Return Cursor filenames that differ from Scope's last applied hashes.

    Ignores non-Cursor keys in the shared last-applied hash map (Claude/Codex).
    """
    expected = load_last_applied_hashes(paths)
    if not expected:
        return []
    layout = detect_cursor(paths)
    conflicts: list[str] = []
    for name, digest in expected.items():
        if name not in _CURSOR_HASH_NAMES:
            continue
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
    rec = state.record_for("cursor")
    bid = (
        (rec.original_backup_id or rec.backup_id)
        if rec
        else (state.original_backup_id or state.backup_id)
    )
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
    clear_adapter_state(paths, "cursor")
    remaining = load_state(paths)
    if remaining is None:
        from scope.adapters.cursor.runtime import remove_runtime

        remove_runtime(paths)
    emit_adapter_event(
        paths,
        "rollback",
        adapter=AdapterId.CURSOR,
        evidence=EvidenceKind.OBSERVED,
        backup_id=bid,
        restored=restored,
        force=force,
        conflicts=conflicts,
    )
    return restored
