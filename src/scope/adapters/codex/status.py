"""Honest Codex status — distinguish CLI vs app; never claim hook trust."""

from __future__ import annotations

from scope.adapters.base import AdapterId, StatusRow
from scope.adapters.codex.detect import detect_codex
from scope.adapters.codex.hooks_merge import is_scope_group, read_hooks
from scope.config.paths import ScopePaths
from scope.config.state import load_state
from scope.core.labels import CoverageLabel


def codex_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_codex(paths)
    state = load_state(paths)
    rec = state.record_for("codex") if state else None
    installed = bool(rec and rec.backup_id)

    hooks_doc = read_hooks(layout.hooks_path)
    scope_hook = False
    if isinstance(hooks_doc, dict):
        groups = hooks_doc.get("PreToolUse") or []
        if isinstance(groups, list):
            scope_hook = any(is_scope_group(g) for g in groups)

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
            agent=CoverageLabel.ADVISORY,
            hook=(
                CoverageLabel.CONFIGURED_UNVERIFIED if scope_hook else CoverageLabel.UNSUPPORTED
            ),
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=(
                "hooks.json present but Codex requires `/hooks` trust before run; "
                "per-command Scope policy unsupported until trusted live session"
                if scope_hook
                else "no Scope hooks.json entry"
            ),
            adapter=aid,
        ),
        StatusRow(
            capability="Per-command Scope policy",
            agent=CoverageLabel.UNSUPPORTED if not scope_hook else CoverageLabel.ADVISORY,
            hook=(
                CoverageLabel.CONFIGURED_UNVERIFIED if scope_hook else CoverageLabel.UNSUPPORTED
            ),
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=(
                "Depends on trusted Codex hooks; without CLI login/trust → not enforced-verified"
            ),
            adapter=aid,
        ),
    ]
    return rows
