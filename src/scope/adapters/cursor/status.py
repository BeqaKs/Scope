"""Honest status rows for Cursor + Scope install + Phase 2 enforcement."""

from __future__ import annotations

import sys
from dataclasses import dataclass

from scope.adapters.cursor.detect import detect_cursor
from scope.adapters.cursor.hooks_merge import is_scope_hook_entry
from scope.config.manifest import is_sandbox_managed, load_manifest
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


def _os_backend_label() -> tuple[CoverageLabel, str]:
    if sys.platform == "darwin":
        return (
            CoverageLabel.ENFORCED_VERIFIED,
            "Seatbelt via `scope run` / `scope verify` (macOS 27.0.1 PoC verified; Phase 2 profile adds RO login rc)",
        )
    if sys.platform == "linux":
        try:
            from scope.enforcement.landlock import landlock_available

            ok, detail = landlock_available()
            if ok:
                return CoverageLabel.ENFORCED_VERIFIED, f"Landlock via `scope run` / `scope verify` ({detail})"
            return CoverageLabel.FAILED, detail
        except Exception as exc:  # noqa: BLE001
            return CoverageLabel.FAILED, str(exc)
    return CoverageLabel.UNSUPPORTED, f"platform {sys.platform}"


def cursor_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_cursor(paths)
    state = load_state(paths)
    hooks_doc = layout.read_json("hooks.json")
    sandbox_doc = layout.read_json("sandbox.json")
    manifest = load_manifest(paths)

    scope_hook_installed = False
    if isinstance(hooks_doc, dict):
        hooks = hooks_doc.get("hooks") or {}
        if isinstance(hooks, dict):
            for entries in hooks.values():
                if isinstance(entries, list) and any(is_scope_hook_entry(e) for e in entries):
                    scope_hook_installed = True
                    break

    sandbox_managed = is_sandbox_managed(
        paths, sandbox_doc if isinstance(sandbox_doc, dict) else None
    )
    embedded_markers = isinstance(sandbox_doc, dict) and (
        "_scopeManaged" in sandbox_doc or "_scopeManagedKeys" in sandbox_doc
    )
    os_label, os_detail = _os_backend_label()

    rows = [
        StatusRow(
            capability="Cursor detected (user-level)",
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
            capability="Policy engine via Cursor hook",
            agent=CoverageLabel.ADVISORY,
            hook=CoverageLabel.CONFIGURED_UNVERIFIED if scope_hook_installed else CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail="Fail-closed deny/allow; does not constrain subprocesses alone",
        ),
        StatusRow(
            capability="Strict beforeShellExecution ask",
            agent=CoverageLabel.CONFIGURED_UNVERIFIED,
            hook=CoverageLabel.CONFIGURED_UNVERIFIED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail="D015: not advertised; verification check pending — hook emits allow/deny only",
        ),
        StatusRow(
            capability="Cursor sandbox.json managed (side manifest)",
            agent=CoverageLabel.CONFIGURED_UNVERIFIED if sandbox_managed else CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.ADVISORY,
            os_enforced=CoverageLabel.CONFIGURED_UNVERIFIED if sandbox_managed else CoverageLabel.UNSUPPORTED,
            detail=(
                "legacy embedded markers present — will migrate on next setup"
                if embedded_markers
                else f"keys={manifest.get('sandbox_keys')}"
            ),
        ),
        StatusRow(
            capability="OS FS boundary (Seatbelt/Landlock wrap)",
            agent=CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.ADVISORY,
            os_enforced=os_label,
            detail=os_detail,
        ),
        StatusRow(
            capability="Network deny under Scope OS wrap",
            agent=CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.ADVISORY,
            os_enforced=(
                CoverageLabel.CONFIGURED_UNVERIFIED
                if sys.platform == "darwin"
                else CoverageLabel.UNSUPPORTED
            ),
            detail=(
                "Seatbelt (deny network*) in wrap — not yet separately probed in status"
                if sys.platform == "darwin"
                else "Landlock wrap does not enforce IP network; unsupported"
            ),
        ),
        StatusRow(
            capability="Login-shell rc read-only under OS wrap",
            agent=CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.UNSUPPORTED,
            os_enforced=(
                CoverageLabel.CONFIGURED_UNVERIFIED
                if sys.platform == "darwin"
                else CoverageLabel.UNSUPPORTED
            ),
            detail=(
                "D013 Seatbelt: RO ~/.profile and siblings — confirm with scope verify on Mac"
                if sys.platform == "darwin"
                else "Landlock cannot grant file-granular $HOME reads without opening ~/.ssh"
            ),
        ),
    ]
    return rows


def format_status_table(rows: list[StatusRow]) -> str:
    lines = [
        f"{'Capability':<48} {'Agent':<22} {'Hook':<22} {'OS':<22}",
        "-" * 116,
    ]
    for row in rows:
        lines.append(
            f"{row.capability:<48} {row.agent.value:<22} {row.hook.value:<22} {row.os_enforced.value:<22}"
        )
        if row.detail:
            lines.append(f"  detail: {row.detail}")
    return "\n".join(lines)
