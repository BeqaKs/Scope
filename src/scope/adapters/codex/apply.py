"""Apply / rollback Codex config.toml (+ optional hooks.json) with backup."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from scope.adapters.backup import create_backup, restore_backup
from scope.adapters.base import AdapterId, ApplyResult, RollbackResult
from scope.adapters.codex.config_merge import apply_profile_to_toml, write_toml
from scope.adapters.codex.detect import detect_codex
from scope.adapters.codex.hooks_merge import merge_hooks, read_hooks, write_hooks
from scope.adapters.events import emit_adapter_event
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName, get_profile
from scope.config.state import ScopeState, clear_adapter_state, load_state, save_state
from scope.core.models import EvidenceKind

HASH_CONFIG = "codex_config.toml"
HASH_HOOKS = "codex_hooks.json"


def _install_guard_copy(paths: ScopePaths) -> Path:
    paths.ensure()
    dest = paths.hooks_dir / "codex_guard.py"
    src = Path(__file__).with_name("guard.py")
    shutil.copy2(src, dest)
    (paths.hooks_dir / "scope-codex-guard.marker").write_text(
        "scope-codex-guard\n", encoding="utf-8"
    )
    return dest


def _guard_command(
    paths: ScopePaths,
    profile_name: str,
    *,
    wrap_shell: bool,
    rebuild_runtime: bool,
) -> str:
    from scope.adapters.cursor.runtime import safe_hook_command, write_module_launcher

    _install_guard_copy(paths)
    launcher = write_module_launcher(
        paths,
        launcher_name="run_codex_guard",
        module="scope.adapters.codex.guard",
        profile_name=profile_name,
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        comment="Scope Codex hook",
        link_name="scope-codex-guard",
    )
    return safe_hook_command(launcher)


def _save_hashes(paths: ScopePaths, config: Path, hooks: Path | None) -> None:
    from scope.config.manifest import load_last_applied_hashes, save_last_applied_hashes

    hashes = load_last_applied_hashes(paths)
    if config.is_file():
        hashes[HASH_CONFIG] = hashlib.sha256(config.read_bytes()).hexdigest()
    if hooks is not None and hooks.is_file():
        hashes[HASH_HOOKS] = hashlib.sha256(hooks.read_bytes()).hexdigest()
    save_last_applied_hashes(paths, hashes)


def apply_codex_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    wrap_shell: bool | None = None,
    rebuild_runtime: bool = False,
    create_config_dir: bool = True,
    install_hooks: bool = True,
    trust_codex_hooks: bool = False,
) -> ApplyResult:
    profile = get_profile(profile_name)
    layout = detect_codex(paths)
    created = False
    if not layout.user_dir.exists():
        if not create_config_dir:
            raise FileNotFoundError(
                f"Codex config directory not found: {layout.user_dir}"
            )
        layout.user_dir.mkdir(parents=True, exist_ok=True)
        created = True

    prior = load_state(paths)
    prior_rec = prior.record_for("codex") if prior else None
    prior_wrap = bool(prior_rec.wrap_shell_via_scope_run) if prior_rec else False
    wrap = bool(wrap_shell) if wrap_shell is not None else prior_wrap

    sources = [layout.config_path, layout.hooks_path]
    backup = create_backup(
        paths,
        sources,
        meta={
            "profile": profile.name.value,
            "adapter": "codex",
            "wrap_shell": wrap,
            "has_cli": layout.has_cli,
            "has_app": layout.has_app,
        },
    )

    existing_text = (
        layout.config_path.read_text(encoding="utf-8")
        if layout.config_path.is_file()
        else ""
    )
    new_text, changed = apply_profile_to_toml(existing_text, profile.name)
    write_toml(layout.config_path, new_text)
    wrote = [str(layout.config_path)]

    from scope.adapters.codex.trust import TRUST_NEXT_STEPS

    notes = [
        f"Codex sandbox/approval tightened only (changed: {changed or 'none'}).",
        "Never loosens existing sandbox_mode or approval_policy.",
    ]
    if not layout.has_cli and layout.has_app:
        notes.append(
            "Codex app detected without `codex` on PATH — config.toml still applied; "
            "CLI hook probe SKIP until CLI is available."
        )
    elif not layout.has_cli and not layout.has_app:
        notes.append(
            "Neither Codex CLI nor app detected at apply time; config written under "
            f"{layout.user_dir} for when Codex is installed."
        )

    if install_hooks:
        guard_cmd = _guard_command(
            paths,
            profile.name.value,
            wrap_shell=wrap,
            rebuild_runtime=rebuild_runtime,
        )
        existing_hooks = read_hooks(layout.hooks_path)
        merged_hooks = merge_hooks(existing_hooks, guard_command=guard_cmd)
        write_hooks(layout.hooks_path, merged_hooks)
        wrote.append(str(layout.hooks_path))
        notes.append(
            "hooks.json HooksFile installed under hooks.PreToolUse "
            "(Bash + apply_patch/Edit/Write; statusMessage 'Scope guard')."
        )
        if trust_codex_hooks:
            from scope.adapters.codex.trust import (
                CodexHookTrustStatus,
                write_scope_hook_trust,
            )

            trust_report = write_scope_hook_trust(
                hooks_path=layout.hooks_path,
                config_path=layout.config_path,
                hooks_doc=merged_hooks,
            )
            if trust_report.status == CodexHookTrustStatus.TRUSTED:
                notes.append(
                    "Codex hook trust recorded in config.toml hooks.state "
                    f"(hash {trust_report.current_hash})."
                )
            else:
                notes.append(
                    "Per-command Scope policy is INACTIVE until the Scope hook is trusted."
                )
                notes.append(
                    f"Codex hook trust write did not activate: {trust_report.detail}"
                )
        else:
            notes.append(
                "Per-command Scope policy is INACTIVE until the Scope hook is trusted."
            )
            notes.extend(TRUST_NEXT_STEPS)

    state = prior or ScopeState()
    state.profile = profile.name
    original_id = (
        (prior_rec.original_backup_id if prior_rec else None) or backup.backup_id
    )
    state.upsert_adapter(
        "codex",
        backup_id=backup.backup_id,
        original_backup_id=original_id,
        wrap_shell=wrap,
        notes=notes,
    )
    save_state(paths, state)
    _save_hashes(
        paths,
        layout.config_path,
        layout.hooks_path if install_hooks else None,
    )

    emit_adapter_event(
        paths,
        "apply_profile",
        adapter=AdapterId.CODEX,
        evidence=EvidenceKind.OBSERVED,
        profile=profile.name.value,
        backup_id=backup.backup_id,
        wrote=wrote,
        changed_keys=changed,
        has_cli=layout.has_cli,
        has_app=layout.has_app,
    )
    from scope.hardening.alerts import clear_python_missing_alert
    from scope.hardening.integrity import record_integrity

    clear_python_missing_alert(paths)
    record_integrity(paths)
    return ApplyResult(
        adapter=AdapterId.CODEX,
        profile=profile.name,
        backup_id=backup.backup_id,
        wrote=wrote,
        created_config_dir=created,
        notes=notes,
    )


class CodexRollbackConflictError(RuntimeError):
    """Codex config changed after Scope's last apply."""


def detect_codex_rollback_conflicts(paths: ScopePaths) -> list[str]:
    from scope.adapters.codex.config_merge import hash_config_ignoring_scope_hook_trust
    from scope.config.manifest import load_last_applied_hashes

    expected = load_last_applied_hashes(paths)
    layout = detect_codex(paths)
    conflicts: list[str] = []
    if HASH_CONFIG in expected:
        if not layout.config_path.is_file():
            conflicts.append(HASH_CONFIG)
        else:
            current = layout.config_path.read_text(encoding="utf-8")
            raw_hash = hashlib.sha256(current.encode("utf-8")).hexdigest()
            if raw_hash != expected[HASH_CONFIG]:
                # /hooks trust writes Scope hooks.state — expected; not a conflict.
                if (
                    hash_config_ignoring_scope_hook_trust(current, layout.hooks_path)
                    != expected[HASH_CONFIG]
                ):
                    conflicts.append(HASH_CONFIG)
    if HASH_HOOKS in expected:
        if not layout.hooks_path.is_file() or hashlib.sha256(layout.hooks_path.read_bytes()).hexdigest() != expected[HASH_HOOKS]:
            conflicts.append(HASH_HOOKS)
    return conflicts


def rollback_codex(paths: ScopePaths, *, force: bool = False) -> RollbackResult:
    state = load_state(paths)
    if not state:
        raise FileNotFoundError("No Scope install state; nothing to roll back.")
    rec = state.record_for("codex")
    if not rec:
        raise FileNotFoundError("No Codex adapter install recorded.")
    bid = rec.original_backup_id or rec.backup_id
    if not bid:
        raise FileNotFoundError("No Codex backup id recorded.")
    backup_dir = paths.backups_dir / bid
    if not backup_dir.is_dir():
        raise FileNotFoundError(f"Backup not found: {backup_dir}")
    conflicts = detect_codex_rollback_conflicts(paths)
    if conflicts and not force:
        raise CodexRollbackConflictError(
            "Codex config changed after Scope's last apply "
            f"({', '.join(conflicts)}). Re-run with --force."
        )
    restored = restore_backup(backup_dir)
    layout = detect_codex(paths)
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    backed = {entry["source"] for entry in manifest.get("files", [])}
    for path in (layout.config_path, layout.hooks_path):
        if path.is_file() and str(path) not in backed:
            path.unlink()
            restored.append(str(path) + " (removed)")
    clear_adapter_state(paths, "codex")
    from scope.config.manifest import load_last_applied_hashes, save_last_applied_hashes

    hashes = load_last_applied_hashes(paths)
    hashes.pop(HASH_CONFIG, None)
    hashes.pop(HASH_HOOKS, None)
    save_last_applied_hashes(paths, hashes)
    emit_adapter_event(
        paths,
        "rollback",
        adapter=AdapterId.CODEX,
        evidence=EvidenceKind.OBSERVED,
        backup_id=bid,
        restored=restored,
        force=force,
        conflicts=conflicts,
    )
    return RollbackResult(
        adapter=AdapterId.CODEX,
        backup_id=bid,
        restored=restored,
        force=force,
        conflicts=conflicts,
    )


def uninstall_codex(paths: ScopePaths, *, restore: bool = True) -> list[str]:
    restored: list[str] = []
    layout = detect_codex(paths)
    from scope.adapters.codex.trust import clear_scope_hook_trust

    if restore:
        try:
            restored = rollback_codex(paths, force=True).restored
        except FileNotFoundError:
            clear_adapter_state(paths, "codex")
    else:
        clear_adapter_state(paths, "codex")
    # Drop Scope-owned hooks.state even after restore, so trust cannot outlive uninstall.
    if clear_scope_hook_trust(
        hooks_path=layout.hooks_path, config_path=layout.config_path
    ):
        restored.append(f"{layout.config_path} (cleared Scope hooks.state trust)")
    emit_adapter_event(
        paths,
        "uninstall",
        adapter=AdapterId.CODEX,
        evidence=EvidenceKind.OBSERVED,
        restored=restored,
        restore=restore,
    )
    return restored
