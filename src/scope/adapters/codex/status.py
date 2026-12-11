"""Honest Codex status — CLI vs app; hook trust via D033 (never claim active without hash)."""

from __future__ import annotations

from scope.adapters.base import AdapterId, StatusRow
from scope.adapters.codex.detect import detect_codex
from scope.adapters.codex.hooks_merge import read_hooks
from scope.adapters.codex.trust import CodexHookTrustStatus, inspect_codex_hook_trust
from scope.config.paths import ScopePaths
from scope.config.state import load_state
from scope.core.labels import CoverageLabel


def codex_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_codex(paths)
    state = load_state(paths)
    rec = state.record_for("codex") if state else None
    installed = bool(rec and rec.backup_id)

    hooks_doc = read_hooks(layout.hooks_path)
    trust = inspect_codex_hook_trust(
        hooks_path=layout.hooks_path,
        config_path=layout.config_path,
        hooks_doc=hooks_doc,
    )
    scope_hook = trust.status != CodexHookTrustStatus.ABSENT
    trust_active = trust.is_active

    aid = AdapterId.CODEX
    detect_bits = []
    if layout.has_cli:
        detect_bits.append(f"cli={layout.cli_path}")
        if layout.cli_version:
            detect_bits.append(layout.cli_version)
    else:
        detect_bits.append("cli=absent")
    if layout.has_app:
        detect_bits.append(f"app={layout.app_path}")
    else:
        detect_bits.append("app=absent")
    detect_bits.append(str(layout.user_dir))

    if not scope_hook:
        hook_label = CoverageLabel.UNSUPPORTED
        hook_detail = "no Scope hooks.json entry"
        policy_label = CoverageLabel.UNSUPPORTED
        policy_detail = "no Scope PreToolUse hook"
        agent_policy = CoverageLabel.UNSUPPORTED
    elif trust_active:
        # Live Mac baseline: VERIFICATION_LOG 2026-12-02 @ e99afe1 (when trusted).
        hook_label = CoverageLabel.ENFORCED_VERIFIED
        hook_detail = (
            f"{trust.detail}; live-verified on macOS 2026-12-02 "
            "(Bash sensitive/outside deny + in-workspace apply_patch allow; "
            "see docs/VERIFICATION_LOG.md); native Codex sandbox still provider-owned"
        )
        policy_label = CoverageLabel.ENFORCED_VERIFIED
        policy_detail = (
            "trusted_hash matches; live-verified on macOS for sensitive read / "
            "outside write / in-workspace apply_patch (VERIFICATION_LOG); "
            "untrusted installs stay INACTIVE"
        )
        agent_policy = CoverageLabel.ADVISORY
    else:
        hook_label = CoverageLabel.FAILED
        hook_detail = trust.detail
        policy_label = CoverageLabel.FAILED
        policy_detail = (
            "INACTIVE: Codex skips untrusted/stale Scope hooks — "
            "scope setup --adapter codex --trust-codex-hooks (or /hooks); "
            "see docs/VERIFICATION_LOG.md"
        )
        agent_policy = CoverageLabel.FAILED

    rows = [
        StatusRow(
            capability="Codex detected (CLI and/or app)",
            agent=(
                CoverageLabel.CONFIGURED_UNVERIFIED
                if layout.present
                else CoverageLabel.FAILED
            ),
            hook=CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail="; ".join(detect_bits),
            adapter=aid,
        ),
        StatusRow(
            capability="sandbox_mode / approval_policy",
            agent=(
                CoverageLabel.CONFIGURED_UNVERIFIED if installed else CoverageLabel.UNSUPPORTED
            ),
            hook=CoverageLabel.UNSUPPORTED,
            os_enforced=(
                CoverageLabel.CONFIGURED_UNVERIFIED if installed else CoverageLabel.UNSUPPORTED
            ),
            detail=(
                "Mapped onto Codex native OS sandbox; never loosened; "
                "Scope verify does not probe Codex's sandbox — configured-unverified"
                if installed
                else "run: scope setup --adapter codex"
            ),
            adapter=aid,
        ),
        StatusRow(
            capability="PreToolUse Scope hook",
            agent=CoverageLabel.ADVISORY if scope_hook else CoverageLabel.UNSUPPORTED,
            hook=hook_label,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=hook_detail,
            adapter=aid,
        ),
        StatusRow(
            capability="Per-command Scope policy",
            agent=agent_policy,
            hook=policy_label,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=policy_detail,
            adapter=aid,
        ),
    ]
    return rows
