"""Apply / rollback Claude Code settings with mandatory backup first."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from scope.adapters.backup import create_backup, restore_backup
from scope.adapters.base import AdapterId, ApplyResult, RollbackResult
from scope.adapters.claude_code.detect import detect_claude
from scope.adapters.claude_code.settings_merge import (
    merge_settings,
    strip_scope_hooks,
    write_settings,
)
from scope.adapters.events import emit_adapter_event
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName, get_profile
from scope.config.state import ScopeState, clear_adapter_state, load_state, save_state
from scope.core.models import EvidenceKind

HASH_NAME = "claude_settings.json"


def _install_guard_copy(paths: ScopePaths) -> Path:
    paths.ensure()
    dest = paths.hooks_dir / "claude_guard.py"
    src = Path(__file__).with_name("guard.py")
    shutil.copy2(src, dest)
    marker = paths.hooks_dir / "scope-claude-guard.marker"
    marker.write_text("scope-claude-guard\n", encoding="utf-8")
    return dest


def _guard_command(
    paths: ScopePaths,
    profile_name: str,
    *,
    wrap_shell: bool,
    rebuild_runtime: bool,
    workspace: Path,
) -> str:
    from scope.adapters.cursor.runtime import (
        RuntimeInstallError,
        remove_runtime,
        safe_hook_command,
        write_module_launcher,
    )

    _install_guard_copy(paths)
    try:
        launcher = write_module_launcher(
            paths,
            launcher_name="run_claude_guard",
            module="scope.adapters.claude_code.guard",
            profile_name=profile_name,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            comment="Scope Claude Code hook",
            link_name="scope-claude-guard",
        )
        ok, detail = _probe_claude_live(
            paths, workspace=workspace, command="echo hi", wrap_shell=wrap_shell
        )
        if not ok:
            state = load_state(paths)
            if state is None or (
                "cursor" not in state.adapters and "codex" not in state.adapters
            ):
                remove_runtime(paths)
            raise RuntimeInstallError(f"claude hook live check failed: {detail}")
    except RuntimeInstallError:
        raise
    return safe_hook_command(launcher)


def _probe_claude_live(
    paths: ScopePaths,
    *,
    workspace: Path,
    command: str,
    wrap_shell: bool,
) -> tuple[bool, str]:
    import json
    import os
    import subprocess

    from scope.adapters.cursor.runtime import effective_hook_python

    launcher = paths.hooks_dir / "run_claude_guard"
    if not launcher.is_file():
        return False, "missing run_claude_guard"
    # D044: after an installed-dist switch, ~/.scope/runtime/bin/python is gone
    # and hooks use the tool-venv interpreter (mode=cli_venv).
    rt = effective_hook_python(paths)
    if rt is None or not rt.is_file():
        return False, "missing hook python (runtime or CLI venv)"
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": str(workspace),
        "workspace_roots": [str(workspace)],
    }
    env = os.environ.copy()
    env["SCOPE_HOME"] = str(paths.scope_home)
    env.pop("PYTHONPATH", None)
    # D045: live self-test must not append to activity.jsonl.
    env["SCOPE_PROBE"] = "1"
    if wrap_shell:
        env["SCOPE_WRAP"] = "1"
    else:
        env.pop("SCOPE_WRAP", None)
    proc = subprocess.run(
        [str(rt), "-m", "scope.adapters.claude_code.guard"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    raw = (proc.stdout or "").strip()
    # D031: policy allow → empty stdout / exit 0 (passthrough). Deny → JSON + exit 2.
    if wrap_shell and command == "echo hi":
        if proc.returncode != 2 or not raw:
            return False, f"wrap mode expected deny wire; rc={proc.returncode} out={raw[:120]!r}"
    if not wrap_shell and command == "echo hi":
        if proc.returncode == 0 and not raw:
            return True, "passthrough allow (no permissionDecision)"
        if proc.returncode == 2:
            # Unsafe workspace deny is still OK for a HOME cwd probe.
            return True, f"deny wire rc=2 out={raw[:80]!r}"
        return False, f"expected empty passthrough allow; rc={proc.returncode} out={raw[:120]!r}"

    if not raw:
        if proc.returncode == 0:
            return True, "passthrough (no decision)"
        return False, f"empty stdout with rc={proc.returncode}"
    try:
        out = json.loads(raw)
    except json.JSONDecodeError:
        return False, f"non-JSON: {raw[:200]!r}; stderr={(proc.stderr or '')[:200]}"
    specific = out.get("hookSpecificOutput") if isinstance(out, dict) else None
    if not isinstance(specific, dict):
        return False, f"missing hookSpecificOutput: {out!r}"
    decision = specific.get("permissionDecision")
    if decision == "allow":
        return False, "D031: must not emit permissionDecision allow"
    if decision not in {"deny", "ask"}:
        return False, f"bad decision: {decision!r}"
    return True, f"decision={decision}"


def _load_hashes(paths: ScopePaths) -> dict[str, str]:
    from scope.config.manifest import load_last_applied_hashes

    return load_last_applied_hashes(paths)


def _save_claude_hash(paths: ScopePaths, settings_path: Path) -> None:
    from scope.config.manifest import load_last_applied_hashes, save_last_applied_hashes

    hashes = load_last_applied_hashes(paths)
    if settings_path.is_file():
        hashes[HASH_NAME] = hashlib.sha256(settings_path.read_bytes()).hexdigest()
    save_last_applied_hashes(paths, hashes)


def apply_claude_profile(
    paths: ScopePaths,
    profile_name: ProfileName | str,
    *,
    wrap_shell: bool | None = None,
    rebuild_runtime: bool = False,
    create_config_dir: bool = True,
    workspace: Path | None = None,
) -> ApplyResult:
    profile = get_profile(profile_name)
    layout = detect_claude(paths)
    created = False
    if not layout.user_dir.exists():
        if not create_config_dir:
            raise FileNotFoundError(
                f"Claude config directory not found: {layout.user_dir}. "
                "Install Claude Code once, or pass --create-config-dir."
            )
        layout.user_dir.mkdir(parents=True, exist_ok=True)
        created = True

    prior = load_state(paths)
    prior_rec = prior.record_for("claude_code") if prior else None
    prior_wrap = bool(prior_rec.wrap_shell_via_scope_run) if prior_rec else False
    wrap = bool(wrap_shell) if wrap_shell is not None else prior_wrap

    backup = create_backup(
        paths,
        [layout.settings_path],
        meta={"profile": profile.name.value, "adapter": "claude_code", "wrap_shell": wrap},
    )

    from scope.adapters.cursor.runtime import RuntimeInstallError

    ws = workspace or Path.cwd()
    try:
        guard_cmd = _guard_command(
            paths,
            profile.name.value,
            wrap_shell=wrap,
            rebuild_runtime=rebuild_runtime,
            workspace=ws,
        )
    except RuntimeInstallError as exc:
        raise RuntimeError(
            f"Scope Claude hook runtime setup failed; settings.json was NOT modified. {exc}"
        ) from exc

    existing = layout.read_settings()
    if existing is not None and not isinstance(existing, dict):
        raise ValueError("settings.json must be a JSON object")
    merged = merge_settings(
        existing if isinstance(existing, dict) else None,
        guard_command=guard_cmd,
        fail_closed=True,
        tighten_permissions=True,
    )
    write_settings(layout.settings_path, merged)

    ok, detail = _probe_claude_live(
        paths, workspace=ws, command="echo hi", wrap_shell=wrap
    )
    if not ok:
        restore_backup(paths.backups_dir / backup.backup_id)
        clear_adapter_state(paths, "claude_code")
        raise RuntimeError(
            f"Claude hook live check failed after writing settings; restored backup. {detail}"
        )

    notes = [
        "Claude Code PreToolUse → Scope policy (fail-closed; onFailure=block).",
        "updatedInput rewrite documented but configured-unverified; wrap=deny-until-scope-run.",
        "permissions.deny/ask preserved; blockWritesOutsideWorkingDirectories tightened only.",
        "OS FS enforcement still via `scope run` / `scope verify`.",
    ]
    state = prior or ScopeState()
    state.profile = profile.name
    original_id = (
        (prior_rec.original_backup_id if prior_rec else None) or backup.backup_id
    )
    state.upsert_adapter(
        "claude_code",
        backup_id=backup.backup_id,
        original_backup_id=original_id,
        wrap_shell=wrap,
        notes=notes,
    )
    save_state(paths, state)
    _save_claude_hash(paths, layout.settings_path)

    wrote = [str(layout.settings_path)]
    emit_adapter_event(
        paths,
        "apply_profile",
        adapter=AdapterId.CLAUDE_CODE,
        evidence=EvidenceKind.OBSERVED,
        profile=profile.name.value,
        backup_id=backup.backup_id,
        wrote=wrote,
        guard=guard_cmd,
    )
    from scope.hardening.alerts import clear_python_missing_alert
    from scope.hardening.integrity import record_integrity

    clear_python_missing_alert(paths)
    record_integrity(paths)
    return ApplyResult(
        adapter=AdapterId.CLAUDE_CODE,
        profile=profile.name,
        backup_id=backup.backup_id,
        wrote=wrote,
        created_config_dir=created,
        notes=notes,
    )


class ClaudeRollbackConflictError(RuntimeError):
    """settings.json changed after Scope's last apply; refusing silent clobber."""


def detect_claude_rollback_conflicts(paths: ScopePaths) -> list[str]:
    expected = _load_hashes(paths).get(HASH_NAME)
    if not expected:
        return []
    layout = detect_claude(paths)
    if not layout.settings_path.is_file():
        return [HASH_NAME]
    current = hashlib.sha256(layout.settings_path.read_bytes()).hexdigest()
    return [HASH_NAME] if current != expected else []


def rollback_claude(paths: ScopePaths, *, force: bool = False) -> RollbackResult:
    state = load_state(paths)
    if not state:
        raise FileNotFoundError("No Scope install state; nothing to roll back.")
    rec = state.record_for("claude_code")
    if not rec:
        raise FileNotFoundError("No Claude Code adapter install recorded.")
    bid = rec.original_backup_id or rec.backup_id
    if not bid:
        raise FileNotFoundError("No Claude Code backup id recorded.")
    backup_dir = paths.backups_dir / bid
    if not backup_dir.is_dir():
        raise FileNotFoundError(f"Backup not found: {backup_dir}")
    conflicts = detect_claude_rollback_conflicts(paths)
    if conflicts and not force:
        raise ClaudeRollbackConflictError(
            "Claude settings.json changed after Scope's last apply. "
            "Re-run with --force to discard those edits."
        )
    restored = restore_backup(backup_dir)
    # If settings.json was created by Scope and absent from backup, remove it.
    layout = detect_claude(paths)
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    backed = {entry["source"] for entry in manifest.get("files", [])}
    if layout.settings_path.is_file() and str(layout.settings_path) not in backed:
        # Prefer strip Scope hooks over deleting whole file if user may have added keys
        # after an empty backup — but empty backup means file was created by us.
        layout.settings_path.unlink()
        restored.append(str(layout.settings_path) + " (removed)")
    clear_adapter_state(paths, "claude_code")
    hashes = _load_hashes(paths)
    hashes.pop(HASH_NAME, None)
    from scope.config.manifest import save_last_applied_hashes

    save_last_applied_hashes(paths, hashes)
    emit_adapter_event(
        paths,
        "rollback",
        adapter=AdapterId.CLAUDE_CODE,
        evidence=EvidenceKind.OBSERVED,
        backup_id=bid,
        restored=restored,
        force=force,
        conflicts=conflicts,
    )
    return RollbackResult(
        adapter=AdapterId.CLAUDE_CODE,
        backup_id=bid,
        restored=restored,
        force=force,
        conflicts=conflicts,
    )


def uninstall_claude(paths: ScopePaths, *, restore: bool = True) -> list[str]:
    restored: list[str] = []
    if restore:
        try:
            result = rollback_claude(paths, force=True)
            restored = result.restored
        except FileNotFoundError:
            # Strip hooks if present without full state.
            layout = detect_claude(paths)
            existing = layout.read_settings()
            if existing:
                stripped = strip_scope_hooks(existing)
                if stripped is not None:
                    write_settings(layout.settings_path, stripped)
                    restored.append(str(layout.settings_path))
            clear_adapter_state(paths, "claude_code")
    else:
        clear_adapter_state(paths, "claude_code")
    emit_adapter_event(
        paths,
        "uninstall",
        adapter=AdapterId.CLAUDE_CODE,
        evidence=EvidenceKind.OBSERVED,
        restored=restored,
        restore=restore,
    )
    return restored
