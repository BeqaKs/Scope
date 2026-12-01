"""Honest status rows — enforced-verified only when session probes passed."""

from __future__ import annotations

import sys
from dataclasses import dataclass

from scope.adapters.cursor.detect import detect_cursor
from scope.adapters.cursor.hooks_merge import is_scope_hook_entry
from scope.config.manifest import is_sandbox_managed, load_manifest
from scope.config.paths import ScopePaths
from scope.config.state import load_state
from scope.core.labels import CoverageLabel
from scope.enforcement.probes import passed_probes


@dataclass(frozen=True)
class StatusRow:
    capability: str
    agent: CoverageLabel
    hook: CoverageLabel
    os_enforced: CoverageLabel
    detail: str


def _label_from_probes(required: set[str], paths: ScopePaths, *, unsupported_detail: str) -> tuple[CoverageLabel, str]:
    passed = passed_probes(paths)
    if not required:
        return CoverageLabel.UNSUPPORTED, unsupported_detail
    if required.issubset(passed):
        return CoverageLabel.ENFORCED_VERIFIED, f"probes ok: {sorted(required)}"
    missing = sorted(required - passed)
    if passed_probes(paths) or passed:
        return CoverageLabel.CONFIGURED_UNVERIFIED, f"missing probes this session: {missing}; run scope verify"
    return CoverageLabel.CONFIGURED_UNVERIFIED, f"no session probe cache; run scope verify (need {missing})"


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

    fs_required = {
        "allow_workspace_write",
        "deny_ssh_read",
        "deny_outside_write",
        "deny_symlink_ssh_read",
        "deny_cursor_hooks_write",
        "deny_scope_state_write",
    }
    fs_label, fs_detail = _label_from_probes(
        fs_required if sys.platform in {"linux", "darwin"} else set(),
        paths,
        unsupported_detail=f"platform {sys.platform}",
    )

    net_required = {"deny_network_dns", "deny_network_ip"} if sys.platform == "darwin" else set()
    net_label, net_detail = _label_from_probes(
        net_required,
        paths,
        unsupported_detail="Landlock wrap has no IP network enforcement",
    )
    if sys.platform == "darwin" and net_label != CoverageLabel.ENFORCED_VERIFIED:
        net_detail = f"Seatbelt network deny — {net_detail}"

    login_required = {"allow_login_rc_read", "deny_login_rc_write"} if sys.platform == "darwin" else set()
    login_label, login_detail = _label_from_probes(
        login_required,
        paths,
        unsupported_detail="Landlock cannot grant file-granular $HOME reads without opening ~/.ssh",
    )

    hl_required = (
        {
            "deny_hardlink_create_from_protected",
            "hardlink_preflight_detects_alias",
            "allow_hardlink_within_workspace",
        }
        if sys.platform in {"linux", "darwin"}
        else set()
    )
    hl_label, hl_detail = _label_from_probes(
        hl_required,
        paths,
        unsupported_detail=f"platform {sys.platform}",
    )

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
            detail="D015: not advertised; hook emits allow/deny only",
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
            os_enforced=fs_label,
            detail=fs_detail,
        ),
        StatusRow(
            capability="Network deny under Scope OS wrap",
            agent=CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.ADVISORY,
            os_enforced=net_label,
            detail=net_detail,
        ),
        StatusRow(
            capability="Login-shell rc read-only under OS wrap",
            agent=CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.UNSUPPORTED,
            os_enforced=login_label,
            detail=login_detail,
        ),
        StatusRow(
            capability="Hardlink create deny + alias preflight (D016)",
            agent=CoverageLabel.ADVISORY,
            hook=CoverageLabel.ADVISORY,
            os_enforced=hl_label,
            detail=(
                f"{hl_detail}; balanced/autonomous warn, strict refuse on pre-existing aliases"
            ),
        ),
    ]

    wrap_on = bool(state and state.wrap_shell_via_scope_run)
    wrap_probe = "wrap_shell_rewriter_active" in passed_probes(paths)
    # D021: rewriter probe ≠ Cursor honoring updatedCommand — never enforced-verified here.
    if not wrap_on:
        wrap_os = CoverageLabel.UNSUPPORTED
        wrap_detail = "D017 opt-in off; enable with scope setup --wrap-shell"
    elif wrap_probe:
        wrap_os = CoverageLabel.CONFIGURED_UNVERIFIED
        wrap_detail = (
            "wrap enabled; rewriter probe passed; Cursor-side honoring not verified"
        )
    else:
        wrap_os = CoverageLabel.CONFIGURED_UNVERIFIED
        wrap_detail = (
            "wrap enabled; run scope verify for wrap_shell_rewriter_active; "
            "Cursor-side honoring not verified"
        )
    rows.append(
        StatusRow(
            capability="Shell wrap via scope run (D017)",
            agent=CoverageLabel.ADVISORY,
            hook=CoverageLabel.CONFIGURED_UNVERIFIED if wrap_on else CoverageLabel.UNSUPPORTED,
            os_enforced=wrap_os,
            detail=wrap_detail,
        )
    )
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
