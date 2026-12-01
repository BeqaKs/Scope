"""Honest status rows for Cursor + Scope install."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scope.adapters.cursor.detect import detect_cursor
from scope.adapters.cursor.hooks_merge import is_scope_hook_entry
from scope.config.paths import ScopePaths
from scope.config.state import load_state
from scope.core.labels import CoverageLabel


@dataclass(frozen=True)
class StatusRow:
    capability: str
    agent: CoverageLabel
    hook: CoverageLabel
    os_enforced: CoverageLabel
    detail: str


def cursor_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_cursor(paths)
    state = load_state(paths)
    hooks_doc = layout.read_json("hooks.json")
    sandbox_doc = layout.read_json("sandbox.json")

    scope_hook_installed = False
    if isinstance(hooks_doc, dict):
        hooks = hooks_doc.get("hooks") or {}
        if isinstance(hooks, dict):
            for entries in hooks.values():
                if isinstance(entries, list) and any(is_scope_hook_entry(e) for e in entries):
                    scope_hook_installed = True
                    break

    sandbox_managed = isinstance(sandbox_doc, dict) and bool(sandbox_doc.get("_scopeManaged"))

    rows = [
        StatusRow(
            capability="Cursor detected",
            agent=CoverageLabel.CONFIGURED_UNVERIFIED if layout.present else CoverageLabel.FAILED,
            hook=CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=str(layout.user_dir) if layout.present else "no ~/.cursor directory",
        ),
        StatusRow(
            capability="Scope profile installed",
            agent=CoverageLabel.CONFIGURED_UNVERIFIED if state else CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.CONFIGURED_UNVERIFIED if scope_hook_installed else CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=(
                f"profile={state.profile.value} backup={state.backup_id}"
                if state
                else "run: scope setup"
            ),
        ),
        StatusRow(
            capability="Credential path deny via Scope hook",
            agent=CoverageLabel.ADVISORY,
            hook=CoverageLabel.CONFIGURED_UNVERIFIED if scope_hook_installed else CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail="Hook can deny; does not constrain subprocesses alone",
        ),
        StatusRow(
            capability="Cursor sandbox.json managed by Scope",
            agent=CoverageLabel.CONFIGURED_UNVERIFIED if sandbox_managed else CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.ADVISORY,
            os_enforced=CoverageLabel.CONFIGURED_UNVERIFIED if sandbox_managed else CoverageLabel.UNSUPPORTED,
            detail="Provider sandbox — not Scope Seatbelt/Landlock",
        ),
        StatusRow(
            capability="PoC OS FS boundary (Seatbelt/Landlock)",
            agent=CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.ADVISORY,
            os_enforced=CoverageLabel.ENFORCED_VERIFIED,
            detail="Verified 2026-12-01: macOS 27.0.1 Seatbelt + Linux Landlock (see docs/COMPATIBILITY.md)",
        ),
        StatusRow(
            capability="Seatbelt login-shell rc (~/.profile)",
            agent=CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.ADVISORY,
            detail="Observed deny under PoC profile — usability item for Phase 1+",
        ),
    ]
    return rows


def format_status_table(rows: list[StatusRow]) -> str:
    lines = [
        f"{'Capability':<42} {'Agent':<22} {'Hook':<22} {'OS':<22}",
        "-" * 110,
    ]
    for row in rows:
        lines.append(
            f"{row.capability:<42} {row.agent.value:<22} {row.hook.value:<22} {row.os_enforced.value:<22}"
        )
        if row.detail:
            lines.append(f"  detail: {row.detail}")
    return "\n".join(lines)
