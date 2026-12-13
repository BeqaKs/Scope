"""Tamper detection for Scope hook launchers and agent hook config entries."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scope.config.paths import ScopePaths
from scope.hardening.permissions import ensure_private_file

INTEGRITY_VERSION = 1
INTEGRITY_NAME = "integrity.json"


def integrity_path(paths: ScopePaths) -> Path:
    return paths.scope_home / INTEGRITY_NAME


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str | None:
    try:
        return _sha256_bytes(path.read_bytes())
    except OSError:
        return None


def _launcher_names(paths: ScopePaths) -> list[str]:
    names = ["run_cursor_guard", "run_claude_guard", "run_codex_guard", "cursor_guard.py"]
    hooks = paths.hooks_dir
    if hooks.is_dir():
        for child in hooks.iterdir():
            if child.is_file() and child.name.startswith("run_") and "guard" in child.name:
                if child.name not in names:
                    names.append(child.name)
    return names


def _scope_commands_from_cursor(paths: ScopePaths) -> list[str]:
    from scope.adapters.cursor.hooks_merge import is_scope_hook_entry

    hook_file = paths.home / ".cursor" / "hooks.json"
    if not hook_file.is_file():
        return []
    try:
        doc = json.loads(hook_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(doc, dict):
        return []
    hooks = doc.get("hooks") or {}
    if not isinstance(hooks, dict):
        return []
    commands: list[str] = []
    for entries in hooks.values():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if is_scope_hook_entry(entry):
                commands.append(str(entry.get("command") or ""))
    return commands


def _scope_commands_from_claude(paths: ScopePaths) -> list[str]:
    from scope.adapters.claude_code.settings_merge import is_scope_matcher_group

    settings = paths.home / ".claude" / "settings.json"
    if not settings.is_file():
        return []
    try:
        doc = json.loads(settings.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(doc, dict):
        return []
    groups = (doc.get("hooks") or {}).get("PreToolUse") or []
    if not isinstance(groups, list):
        return []
    commands: list[str] = []
    for group in groups:
        if not is_scope_matcher_group(group):
            continue
        for hook in group.get("hooks") or []:
            if isinstance(hook, dict) and hook.get("command"):
                commands.append(str(hook["command"]))
    return commands


def _scope_commands_from_codex(paths: ScopePaths) -> list[str]:
    from scope.adapters.codex.hooks_merge import (
        is_scope_group,
        is_scope_hook_handler,
        read_hooks,
    )

    hooks_path = paths.home / ".codex" / "hooks.json"
    doc = read_hooks(hooks_path)
    if not isinstance(doc, dict):
        return []
    hooks = doc.get("hooks") or {}
    if not isinstance(hooks, dict):
        return []
    commands: list[str] = []
    for entries in hooks.values():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if is_scope_group(entry):
                for hook in entry.get("hooks") or []:
                    if is_scope_hook_handler(hook):
                        commands.append(str(hook.get("command") or ""))
            elif is_scope_hook_handler(entry):
                commands.append(str(entry.get("command") or ""))
    return commands


def _scope_commands_from_file_hook_agents(paths: ScopePaths) -> dict[str, dict[str, Any]]:
    from scope.adapters.file_hook import scope_commands
    from scope.adapters.registry import file_hook_specs

    out: dict[str, dict[str, Any]] = {}
    for aid, spec in file_hook_specs().items():
        defaults = spec.default_files(paths)
        out[aid.value] = {
            "path": str(defaults[0]) if defaults else "",
            "commands": scope_commands(paths, spec),
        }
    return out


def collect_snapshot(paths: ScopePaths) -> dict[str, Any]:
    """Build integrity snapshot from current disk state."""
    hooks: dict[str, Any] = {}
    for name in _launcher_names(paths):
        path = paths.hooks_dir / name
        digest = _sha256_file(path) if path.is_file() else None
        hooks[name] = {
            "path": str(path),
            "sha256": digest,
            "present": path.is_file(),
        }

    agent_configs: dict[str, Any] = {
        "cursor": {
            "path": str(paths.home / ".cursor" / "hooks.json"),
            "commands": _scope_commands_from_cursor(paths),
        },
        "claude_code": {
            "path": str(paths.home / ".claude" / "settings.json"),
            "commands": _scope_commands_from_claude(paths),
        },
        "codex": {
            "path": str(paths.home / ".codex" / "hooks.json"),
            "commands": _scope_commands_from_codex(paths),
        },
        **_scope_commands_from_file_hook_agents(paths),
    }
    for entry in agent_configs.values():
        cmds = entry.get("commands") or []
        blob = "\n".join(cmds).encode("utf-8")
        entry["commands_sha256"] = _sha256_bytes(blob) if cmds else None

    return {
        "version": INTEGRITY_VERSION,
        "recorded_at": datetime.now(UTC).isoformat(),
        "hooks": hooks,
        "agent_configs": agent_configs,
    }


def record_integrity(paths: ScopePaths) -> Path:
    """Write integrity.json (0600) after a successful init/setup/repair."""
    paths.ensure()
    snap = collect_snapshot(paths)
    dest = integrity_path(paths)
    ensure_private_file(dest, json.dumps(snap, indent=2) + "\n")
    return dest


def load_integrity(paths: ScopePaths) -> dict[str, Any] | None:
    path = integrity_path(paths)
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


@dataclass
class IntegrityReport:
    ok: bool
    problems: list[str] = field(default_factory=list)
    missing_record: bool = False

    @property
    def detail(self) -> str:
        if self.missing_record:
            return "no integrity.json (run scope init or scope repair)"
        if self.ok:
            return "ok: launchers and Scope hook commands match recorded hashes"
        return "; ".join(self.problems[:5]) + (
            f" (+{len(self.problems) - 5} more)" if len(self.problems) > 5 else ""
        )


def check_integrity(paths: ScopePaths) -> IntegrityReport:
    recorded = load_integrity(paths)
    if recorded is None:
        # Not installed yet → not a tamper failure.
        state = paths.state_file
        if not state.is_file():
            return IntegrityReport(ok=True, missing_record=True)
        return IntegrityReport(
            ok=False,
            missing_record=True,
            problems=["integrity.json missing while Scope is installed"],
        )

    current = collect_snapshot(paths)
    problems: list[str] = []

    rec_hooks = recorded.get("hooks") or {}
    cur_hooks = current.get("hooks") or {}
    if isinstance(rec_hooks, dict):
        for name, meta in rec_hooks.items():
            if not isinstance(meta, dict):
                continue
            want = meta.get("sha256")
            if not want:
                continue
            got_meta = cur_hooks.get(name) if isinstance(cur_hooks, dict) else None
            got = got_meta.get("sha256") if isinstance(got_meta, dict) else None
            if got is None:
                problems.append(f"launcher missing: {name}")
            elif got != want:
                problems.append(f"launcher modified: {name}")

    rec_cfgs = recorded.get("agent_configs") or {}
    cur_cfgs = current.get("agent_configs") or {}
    if isinstance(rec_cfgs, dict) and isinstance(cur_cfgs, dict):
        for agent, meta in rec_cfgs.items():
            if not isinstance(meta, dict):
                continue
            want_cmds = meta.get("commands") or []
            if not want_cmds:
                continue
            cur_meta = cur_cfgs.get(agent) or {}
            got_cmds = cur_meta.get("commands") if isinstance(cur_meta, dict) else []
            got_cmds = got_cmds or []
            if list(want_cmds) != list(got_cmds):
                problems.append(f"{agent} Scope hook command(s) changed or removed")

    return IntegrityReport(ok=not problems, problems=problems)


def repair_integrity(paths: ScopePaths, *, rebuild_runtime: bool = False) -> list[str]:
    """Restore launchers + re-apply installed adapters, then re-record hashes.

    Returns human-readable step notes.
    """
    from scope.adapters.base import AdapterId
    from scope.config.state import load_state

    notes: list[str] = []
    state = load_state(paths)
    if state is None:
        notes.append("Scope not installed; run scope init")
        return notes

    profile_name = state.profile
    adapters = list(state.adapters.keys()) if state.adapters else []
    if not adapters and state.backup_id:
        adapters = ["cursor"]

    for adapter in adapters:
        try:
            aid = AdapterId(adapter)
        except ValueError:
            notes.append(f"skip unknown adapter {adapter}")
            continue
        rec = state.record_for(adapter)
        wrap = bool(rec.wrap_shell_via_scope_run) if rec else bool(state.wrap_shell_via_scope_run)
        if aid == AdapterId.CURSOR:
            from scope.adapters.cursor.apply import apply_profile

            result = apply_profile(
                paths,
                profile_name,
                wrap_shell=wrap,
                rebuild_runtime=rebuild_runtime,
            )
            notes.append(f"restored Cursor hooks ({len(result.wrote)} files)")
        elif aid == AdapterId.CLAUDE_CODE:
            from scope.adapters.claude_code.apply import apply_claude_profile

            result = apply_claude_profile(
                paths,
                profile_name,
                wrap_shell=wrap,
                rebuild_runtime=rebuild_runtime,
            )
            notes.append(f"restored Claude Code hooks ({len(result.wrote)} files)")
        elif aid == AdapterId.CODEX:
            from scope.adapters.codex.apply import apply_codex_profile

            result = apply_codex_profile(
                paths,
                profile_name,
                wrap_shell=wrap,
                rebuild_runtime=rebuild_runtime,
            )
            notes.append(f"restored Codex hooks ({len(result.wrote)} files)")
        else:
            from scope.adapters.registry import get_adapter

            result = get_adapter(aid).apply(
                paths,
                profile_name,
                wrap_shell=wrap,
                rebuild_runtime=rebuild_runtime,
            )
            notes.append(f"restored {aid.value} hooks ({len(result.wrote)} files)")

    from scope.hardening.alerts import clear_python_missing_alert
    from scope.hardening.leftover_guard import cleanup_leftovers_and_report
    from scope.hardening.permissions import harden_scope_tree

    leftover_notes = cleanup_leftovers_and_report(paths)
    notes.extend(leftover_notes)
    if leftover_notes:
        notes.append(
            f"quarantined {len(leftover_notes)} zz_scope_path_guard leftover(s)"
        )
    harden_scope_tree(paths)
    clear_python_missing_alert(paths)
    record_integrity(paths)
    notes.append("re-recorded integrity.json")
    notes.append("cleared hook_python_missing alert (if any)")
    return notes
