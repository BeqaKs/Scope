"""Honest Claude Code status rows."""

from __future__ import annotations

from scope.adapters.base import AdapterId, StatusRow
from scope.adapters.claude_code.detect import detect_claude
from scope.adapters.claude_code.settings_merge import is_scope_matcher_group
from scope.config.paths import ScopePaths
from scope.config.state import load_state
from scope.core.labels import CoverageLabel


def claude_status_rows(paths: ScopePaths) -> list[StatusRow]:
    layout = detect_claude(paths)
    state = load_state(paths)
    rec = state.record_for("claude_code") if state else None
    installed = bool(rec and rec.backup_id)
    wrap_on = bool(rec and rec.wrap_shell_via_scope_run)

    settings = layout.read_settings()
    scope_hook = False
    if isinstance(settings, dict):
        hooks = settings.get("hooks") or {}
        if isinstance(hooks, dict):
            groups = hooks.get("PreToolUse") or []
            if isinstance(groups, list):
                scope_hook = any(is_scope_matcher_group(g) for g in groups)

    aid = AdapterId.CLAUDE_CODE
    cli_detail = "claude CLI not on PATH"
    if layout.cli_path:
        cli_detail = f"cli={layout.cli_path}"
        if layout.cli_version:
            cli_detail += f" ({layout.cli_version})"

    rows = [
        StatusRow(
            capability="Claude Code detected",
            agent=(
                CoverageLabel.CONFIGURED_UNVERIFIED
                if layout.present
                else CoverageLabel.FAILED
            ),
            hook=CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=f"{layout.user_dir}; {cli_detail}",
            adapter=aid,
        ),
        StatusRow(
            capability="Scope profile installed",
            agent=(
                CoverageLabel.CONFIGURED_UNVERIFIED if installed else CoverageLabel.UNSUPPORTED
            ),
            hook=(
                CoverageLabel.CONFIGURED_UNVERIFIED if scope_hook else CoverageLabel.UNSUPPORTED
            ),
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=(
                f"backup={rec.backup_id}" if rec and rec.backup_id else "run: scope setup --adapter claude-code"
            ),
            adapter=aid,
        ),
        StatusRow(
            capability="PreToolUse policy hook",
            agent=CoverageLabel.ADVISORY,
            hook=(
                CoverageLabel.ENFORCED_VERIFIED
                if scope_hook
                else CoverageLabel.UNSUPPORTED
            ),
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=(
                "Fail-closed PreToolUse (exit 2 / permissionDecision deny); "
                "live-verified on macOS 2026-12-02 (fs.protected + outside write deny, "
                "in-workspace write allow; see docs/VERIFICATION_LOG.md); "
                "Claude native sandbox remains the provider's"
                if scope_hook
                else "no Scope PreToolUse hook"
            ),
            adapter=aid,
        ),
        StatusRow(
            capability="Command rewrite (updatedInput)",
            agent=CoverageLabel.ADVISORY,
            hook=CoverageLabel.CONFIGURED_UNVERIFIED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=(
                "Documented by Claude Code; Scope wrap mode does not rely on it "
                "(deny-until-scope-run, same honesty as Cursor D023)"
            ),
            adapter=aid,
        ),
        StatusRow(
            capability="Preserved permissions deny/ask",
            agent=(
                CoverageLabel.CONFIGURED_UNVERIFIED if installed else CoverageLabel.UNSUPPORTED
            ),
            hook=CoverageLabel.ADVISORY,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=(
                "Merge never removes deny/ask; D031: policy allow is wire passthrough "
                "(no permissionDecision allow) so Claude ask prompts still apply"
            ),
            adapter=aid,
        ),
    ]

    if wrap_on:
        rows.append(
            StatusRow(
                capability="Shell wrap via scope run",
                agent=CoverageLabel.ADVISORY,
                hook=CoverageLabel.CONFIGURED_UNVERIFIED,
                os_enforced=CoverageLabel.UNSUPPORTED,
                detail="Deny unwrapped Bash until `scope run -w <ws> -- /bin/bash -c …`",
                adapter=aid,
            )
        )
    else:
        rows.append(
            StatusRow(
                capability="Shell wrap via scope run",
                agent=CoverageLabel.UNSUPPORTED,
                hook=CoverageLabel.UNSUPPORTED,
                os_enforced=CoverageLabel.UNSUPPORTED,
                detail="opt-in: scope setup --adapter claude-code --wrap-shell",
                adapter=aid,
            )
        )
    return rows
