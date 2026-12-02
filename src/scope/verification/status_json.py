"""Machine-readable ``scope status --json`` / ``scope doctor --json`` payloads."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scope import __version__
from scope.adapters.base import StatusRow, format_status_table
from scope.adapters.claude_code.detect import detect_claude
from scope.adapters.claude_code.status import claude_status_rows
from scope.adapters.codex.detect import detect_codex
from scope.adapters.codex.status import codex_status_rows
from scope.adapters.cursor.detect import detect_cursor
from scope.adapters.cursor.status import cursor_status_rows
from scope.config.paths import ScopePaths
from scope.config.profiles import DEFAULT_PROFILE
from scope.config.state import load_state
from scope.core.labels import CoverageLabel
from scope.enforcement.hardlinks import decide_hardlink_preflight
from scope.verification.doctor import DoctorCheck, run_doctor
from scope.watch.protection import protection_snapshot


def _row_dict(row: StatusRow) -> dict[str, Any]:
    return {
        "capability": row.capability,
        "agent": row.agent.value,
        "hook": row.hook.value,
        "os_enforced": row.os_enforced.value,
        "detail": row.detail,
        "adapter": row.adapter.value if row.adapter else None,
    }


def _check_dict(check: DoctorCheck) -> dict[str, Any]:
    return {
        "name": check.name,
        "label": check.label.value,
        "detail": check.detail,
    }


def status_payload(paths: ScopePaths, *, workspace: Path | None = None) -> dict[str, Any]:
    """Build the JSON document for ``scope status --json``."""
    ws = workspace or Path.cwd()
    state = load_state(paths)
    layout = detect_cursor(paths)
    claude = detect_claude(paths)
    codex = detect_codex(paths)
    installed = sorted(state.adapters) if state and state.adapters else []
    if state and not installed and state.adapter:
        installed = [state.adapter]
    detected: list[str] = []
    if layout.present:
        detected.append("cursor")
    if claude.present:
        detected.append("claude_code")
    if codex.present:
        detected.append("codex")
    rows = [
        *cursor_status_rows(paths),
        *claude_status_rows(paths),
        *codex_status_rows(paths),
    ]
    profile = state.profile if state else DEFAULT_PROFILE
    live = decide_hardlink_preflight(workspace=ws, home=paths.home, profile=profile)
    return {
        "version": __version__,
        "home": str(paths.home),
        "scope_home": str(paths.scope_home),
        "adapters": {
            "installed": installed,
            "detected": detected,
            "primary": state.adapter if state else None,
            "profile": profile.value,
        },
        "presence": {
            "cursor": {"present": layout.present, "dir": str(layout.user_dir)},
            "claude_code": {
                "present": claude.present,
                "dir": str(claude.user_dir),
                "cli": bool(claude.cli_path),
            },
            "codex": {
                "present": codex.present,
                "dir": str(codex.user_dir),
                "cli": codex.has_cli,
                "app": codex.has_app,
            },
        },
        "rows": [_row_dict(r) for r in rows],
        "hardlink_preflight": {
            "action": live.action,
            "detail": live.result.detail,
            "hits": len(live.result.hits),
            "messages": list(live.messages[:10]),
        },
        "table": format_status_table(rows),
    }


def doctor_payload(
    paths: ScopePaths,
    *,
    workspace: Path | None = None,
) -> dict[str, Any]:
    """Build the JSON document for ``scope doctor --json``."""
    ws = workspace or Path.cwd()
    checks = run_doctor(paths, workspace=ws)

    def _reuse(_paths: ScopePaths, *, workspace=None):  # noqa: ANN001
        return checks

    snap = protection_snapshot(paths, workspace=ws, doctor=_reuse)
    failed = [c for c in checks if c.label == CoverageLabel.FAILED]
    return {
        "version": __version__,
        "scope_home": str(paths.scope_home),
        "ok": not failed,
        "failed_count": len(failed),
        "checks": [_check_dict(c) for c in checks],
        "agents": snap.as_dict()["agents"],
        "any_inactive": snap.any_inactive,
    }
