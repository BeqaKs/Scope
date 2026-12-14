"""Shared install / rollback / uninstall for file-hook agents (Devin, Cline, Gemini CLI, Antigravity, Copilot, Kiro).

Each agent supplies a ``FileHookSpec`` (how to render and strip its config) and
a list of ``HookTarget`` files. Backup, launcher, live probe, state, integrity
and the D051-style allow-only stubs are shared here.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scope.adapters.backup import create_backup, restore_backup
from scope.adapters.base import AdapterId, ApplyResult, RollbackResult
from scope.adapters.events import emit_adapter_event
from scope.config.manifest import load_last_applied_hashes, save_last_applied_hashes
from scope.config.paths import ScopePaths
from scope.config.profiles import ProfileName, get_profile
from scope.config.state import ScopeState, clear_adapter_state, load_state, save_state
from scope.core.models import EvidenceKind

HOOK_TIMEOUT_SEC = 15


class FileHookRollbackConflictError(RuntimeError):
    """Agent hook config changed after Scope's last apply; refusing silent clobber."""


RenderFn = Callable[[str | None, str], str]
StripFn = Callable[[Path, str], str | None]
ExtractFn = Callable[[str], list[str]]


@dataclass(frozen=True)
class HookTarget:
    path: Path
    render: RenderFn
    mode: int | None = None
    replaces_foreign: Callable[[str], bool] | None = None


@dataclass(frozen=True)
class FileHookSpec:
    adapter: AdapterId
    launcher_name: str
    guard_module: str
    comment: str
    default_files: Callable[[ScopePaths], list[Path]]
    strip: StripFn
    extract_commands: ExtractFn
    probe_payload: Callable[[Path], dict[str, Any]]
    probe_requires_json: bool = False

    @property
    def key(self) -> str:
        return self.adapter.value


def read_json_object(text: str | None, *, label: str) -> dict[str, Any]:
    """Parse an existing JSON config; refuse (never clobber) when it is not an object."""
    if text is None or not text.strip():
        return {}
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{label} is not valid JSON ({exc.msg}); fix or remove it, then retry"
        ) from exc
    if not isinstance(doc, dict):
        raise ValueError(f"{label} must be a JSON object")
    return doc


def dump_json(doc: dict[str, Any]) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _hash_key(spec: FileHookSpec, path: Path | str) -> str:
    return f"{spec.key}:{path}"


def _save_hashes(paths: ScopePaths, spec: FileHookSpec, files: list[Path]) -> None:
    hashes = load_last_applied_hashes(paths)
    for stale in [k for k in hashes if k.startswith(f"{spec.key}:")]:
        hashes.pop(stale)
    for path in files:
        if path.is_file():
            hashes[_hash_key(spec, path)] = _sha256_file(path)
    save_last_applied_hashes(paths, hashes)


def _drop_hashes(paths: ScopePaths, spec: FileHookSpec) -> None:
    hashes = load_last_applied_hashes(paths)
    kept = {k: v for k, v in hashes.items() if not k.startswith(f"{spec.key}:")}
    if kept != hashes:
        save_last_applied_hashes(paths, kept)


def detect_conflicts(paths: ScopePaths, spec: FileHookSpec) -> list[str]:
    prefix = f"{spec.key}:"
    conflicts: list[str] = []
    for key, want in load_last_applied_hashes(paths).items():
        if not key.startswith(prefix):
            continue
        path = Path(key[len(prefix) :])
        if not path.is_file() or _sha256_file(path) != want:
            conflicts.append(str(path))
    return conflicts


def probe_launcher(
    paths: ScopePaths, spec: FileHookSpec, *, workspace: Path
) -> tuple[bool, str]:
    launcher = paths.hooks_dir / spec.launcher_name
    if not launcher.is_file():
        return False, f"missing {spec.launcher_name}"
    env = os.environ.copy()
    env["SCOPE_HOME"] = str(paths.scope_home)
    env["SCOPE_PROBE"] = "1"
    env.pop("PYTHONPATH", None)
    try:
        proc = subprocess.run(
            [str(launcher)],
            input=json.dumps(spec.probe_payload(workspace)),
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"launcher did not run: {exc}"
    out = (proc.stdout or "").strip()
    if proc.returncode not in {0, 2}:
        return False, f"unexpected exit {proc.returncode}; stderr={(proc.stderr or '')[:200]!r}"
    if out:
        try:
            json.loads(out)
        except json.JSONDecodeError:
            return False, f"non-JSON stdout: {out[:200]!r}"
    elif spec.probe_requires_json and proc.returncode == 0:
        return False, "empty stdout (agent requires a JSON answer)"
    return True, f"rc={proc.returncode}"


def apply_file_hook(
    paths: ScopePaths,
    spec: FileHookSpec,
    profile_name: ProfileName | str,
    *,
    user_dir: Path,
    targets: list[HookTarget],
    wrap_shell: bool | None,
    rebuild_runtime: bool,
    create_config_dir: bool,
    workspace: Path,
    notes: list[str],
    display_name: str,
) -> ApplyResult:
    from scope.adapters.cursor.runtime import (
        RuntimeInstallError,
        safe_hook_command,
        write_module_launcher,
    )

    profile = get_profile(profile_name)
    if len({t.path.name for t in targets}) != len(targets):
        raise ValueError("hook targets must have distinct file names (backup layout)")

    created = False
    if not user_dir.exists():
        if not create_config_dir:
            raise FileNotFoundError(
                f"{display_name} config directory not found: {user_dir}. "
                "Install it once, or pass --create-config-dir."
            )
        created = True

    prior = load_state(paths)
    prior_rec = prior.record_for(spec.key) if prior else None
    prior_wrap = bool(prior_rec.wrap_shell_via_scope_run) if prior_rec else False
    wrap = bool(wrap_shell) if wrap_shell is not None else prior_wrap

    command = safe_hook_command(paths.hooks_dir / spec.launcher_name)
    rendered: list[tuple[HookTarget, str, str | None]] = []
    all_notes = list(notes)
    for target in targets:
        existing = target.path.read_text(encoding="utf-8") if target.path.is_file() else None
        try:
            new_text = target.render(existing, command)
        except ValueError as exc:
            raise ValueError(f"{target.path}: {exc}") from exc
        if (
            existing is not None
            and target.replaces_foreign is not None
            and target.replaces_foreign(existing)
        ):
            all_notes.append(
                f"Replaced an existing hook script at {target.path}; "
                "the original is in the Scope backup and returns on rollback."
            )
        rendered.append((target, new_text, existing))

    if created:
        user_dir.mkdir(parents=True, exist_ok=True)

    managed = sorted({*(prior_rec.managed_files if prior_rec else []), *(str(t.path) for t in targets)})
    backup = create_backup(
        paths,
        [t.path for t in targets],
        meta={
            "profile": profile.name.value,
            "adapter": spec.key,
            "wrap_shell": wrap,
            "managed": [str(t.path) for t in targets],
        },
    )

    try:
        launcher = write_module_launcher(
            paths,
            launcher_name=spec.launcher_name,
            module=spec.guard_module,
            profile_name=profile.name.value,
            wrap_shell=wrap,
            rebuild_runtime=rebuild_runtime,
            comment=spec.comment,
            adapter_id=spec.key,
        )
    except RuntimeInstallError as exc:
        raise RuntimeError(
            f"Scope {display_name} hook runtime setup failed; config was NOT modified. {exc}"
        ) from exc
    if safe_hook_command(launcher) != command:
        raise RuntimeError("launcher path changed while installing hooks")

    from scope.hardening.managed_files import unlock_for_write

    written: list[Path] = []
    for target, new_text, _existing in rendered:
        target.path.parent.mkdir(parents=True, exist_ok=True)
        unlock_for_write(target.path)
        target.path.write_text(new_text, encoding="utf-8")
        if target.mode is not None:
            target.path.chmod(target.mode)
        written.append(target.path)

    ok, detail = probe_launcher(paths, spec, workspace=workspace)
    if not ok:
        restore_backup(paths.backups_dir / backup.backup_id)
        for target, _text, existing in rendered:
            if existing is None and target.path.is_file():
                target.path.unlink()
        raise RuntimeError(
            f"{display_name} hook live check failed after writing config; restored backup. {detail}"
        )

    state = prior or ScopeState()
    state.profile = profile.name
    original_id = (prior_rec.original_backup_id if prior_rec else None) or backup.backup_id
    state.upsert_adapter(
        spec.key,
        backup_id=backup.backup_id,
        original_backup_id=original_id,
        wrap_shell=wrap,
        notes=all_notes,
        managed_files=managed,
    )
    save_state(paths, state)
    _save_hashes(paths, spec, [Path(p) for p in managed])

    wrote = [str(p) for p in written]
    emit_adapter_event(
        paths,
        "apply_profile",
        adapter=spec.adapter,
        evidence=EvidenceKind.OBSERVED,
        profile=profile.name.value,
        backup_id=backup.backup_id,
        wrote=wrote,
        guard=command,
    )
    from scope.hardening.alerts import clear_python_missing_alert
    from scope.hardening.integrity import record_integrity

    clear_python_missing_alert(paths)
    record_integrity(paths)
    return ApplyResult(
        adapter=spec.adapter,
        profile=profile.name,
        backup_id=backup.backup_id,
        wrote=wrote,
        created_config_dir=created,
        notes=all_notes,
    )


def _strip_managed(spec: FileHookSpec, managed: list[str], *, skip: set[str]) -> list[str]:
    from scope.hardening.managed_files import unlock_for_write

    changed: list[str] = []
    for raw in managed:
        if raw in skip:
            continue
        path = Path(raw)
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
            stripped = spec.strip(path, text)
        except (OSError, ValueError):
            continue
        if stripped is None:
            unlock_for_write(path)
            path.unlink()
            changed.append(f"{raw} (removed)")
        elif stripped != text:
            unlock_for_write(path)
            path.write_text(stripped, encoding="utf-8")
            # Preserve/restore exec bit for hook scripts (Cline shims / stubs).
            if stripped.startswith("#!"):
                try:
                    path.chmod(0o755)
                except OSError:
                    pass
            changed.append(f"{raw} (Scope hooks removed)")
    return changed


def rollback_file_hook(
    paths: ScopePaths,
    spec: FileHookSpec,
    *,
    force: bool = False,
    display_name: str,
) -> RollbackResult:
    state = load_state(paths)
    if not state:
        raise FileNotFoundError("No Scope install state; nothing to roll back.")
    rec = state.record_for(spec.key)
    if not rec:
        raise FileNotFoundError(f"No {display_name} adapter install recorded.")
    bid = rec.original_backup_id or rec.backup_id
    if not bid:
        raise FileNotFoundError(f"No {display_name} backup id recorded.")
    backup_dir = paths.backups_dir / bid
    if not backup_dir.is_dir():
        raise FileNotFoundError(f"Backup not found: {backup_dir}")
    conflicts = detect_conflicts(paths, spec)
    if conflicts and not force:
        raise FileHookRollbackConflictError(
            f"{display_name} hook config changed after Scope's last apply "
            f"({', '.join(conflicts)}). Re-run with --force."
        )
    managed = list(rec.managed_files)
    restored = restore_backup(backup_dir)
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    backed = {entry["source"] for entry in manifest.get("files", [])}
    restored.extend(_strip_managed(spec, managed, skip=backed))
    clear_adapter_state(paths, spec.key)
    _drop_hashes(paths, spec)
    emit_adapter_event(
        paths,
        "rollback",
        adapter=spec.adapter,
        evidence=EvidenceKind.OBSERVED,
        backup_id=bid,
        restored=restored,
        force=force,
        conflicts=conflicts,
    )
    return RollbackResult(
        adapter=spec.adapter,
        backup_id=bid,
        restored=restored,
        force=force,
        conflicts=conflicts,
    )


def uninstall_file_hook(
    paths: ScopePaths,
    spec: FileHookSpec,
    *,
    restore: bool = True,
    display_name: str,
) -> list[str]:
    from scope.adapters.cursor.runtime import (
        allow_only_stub_script,
        write_allow_only_hook_stubs,
    )

    state = load_state(paths)
    rec = state.record_for(spec.key) if state else None
    managed = list(rec.managed_files) if rec else []
    restored: list[str] = []

    if rec and restore:
        try:
            if detect_conflicts(paths, spec):
                restored = _strip_managed(spec, managed, skip=set())
            else:
                restored = rollback_file_hook(
                    paths, spec, force=True, display_name=display_name
                ).restored
        except FileNotFoundError:
            restored = _strip_managed(spec, managed, skip=set())
    elif not rec:
        restored = _strip_managed(
            spec, [str(p) for p in spec.default_files(paths)], skip=set()
        )

    clear_adapter_state(paths, spec.key)
    _drop_hashes(paths, spec)

    launcher = paths.hooks_dir / spec.launcher_name
    if rec is not None or launcher.is_file():
        write_allow_only_hook_stubs([launcher], script=allow_only_stub_script(spec.key))

    remaining = load_state(paths)
    if remaining is None:
        from scope.hardening.integrity import integrity_path

        integrity_path(paths).unlink(missing_ok=True)
    else:
        from scope.hardening.integrity import record_integrity

        record_integrity(paths)

    if rec is not None:
        emit_adapter_event(
            paths,
            "uninstall",
            adapter=spec.adapter,
            evidence=EvidenceKind.OBSERVED,
            restored=restored,
            restore=restore,
        )
    return restored


def scope_commands(paths: ScopePaths, spec: FileHookSpec) -> list[str]:
    """Scope hook commands currently present in this agent's config files."""
    state = load_state(paths)
    rec = state.record_for(spec.key) if state else None
    candidates = [*spec.default_files(paths), *(Path(p) for p in (rec.managed_files if rec else []))]
    seen: set[str] = set()
    commands: list[str] = []
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if not path.is_file():
            continue
        try:
            commands.extend(spec.extract_commands(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return commands


def replace_scope_entry(
    container: dict[str, Any],
    event: str,
    entry: dict[str, Any],
    is_scope: Callable[[Any], bool],
    *,
    label: str,
) -> None:
    """Idempotently add ``entry`` to ``container[event]``, dropping prior Scope entries."""
    current = container.get(event)
    if current is None:
        container[event] = [entry]
    elif not isinstance(current, list):
        raise ValueError(f"{label} must be a list")
    else:
        container[event] = [*(item for item in current if not is_scope(item)), entry]


def remove_scope_entries(
    container: dict[str, Any], event: str, is_scope: Callable[[Any], bool]
) -> bool:
    """Drop Scope entries from ``container[event]``; return whether anything changed."""
    current = container.get(event)
    if not isinstance(current, list):
        return False
    kept = [item for item in current if not is_scope(item)]
    if len(kept) == len(current):
        return False
    if kept:
        container[event] = kept
    else:
        container.pop(event)
    return True


def group_handler_commands(
    groups: Any, is_scope_handler: Callable[[Any], bool]
) -> list[str]:
    """Commands of Scope handlers inside ``[{matcher, hooks: [handler]}]`` groups."""
    if not isinstance(groups, list):
        return []
    out: list[str] = []
    for group in groups:
        hooks = group.get("hooks") if isinstance(group, dict) else None
        if not isinstance(hooks, list):
            continue
        out.extend(str(h.get("command") or "") for h in hooks if is_scope_handler(h))
    return out
