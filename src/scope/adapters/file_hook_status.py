"""Honest status rows shared by the file-hook adapters."""

from __future__ import annotations

from scope.adapters.base import StatusRow
from scope.adapters.file_hook import FileHookSpec, scope_commands
from scope.config.paths import ScopePaths
from scope.config.state import load_state
from scope.core.labels import CoverageLabel


def file_hook_status_rows(
    paths: ScopePaths,
    spec: FileHookSpec,
    *,
    display_name: str,
    cli_name: str,
    setup_name: str,
    present: bool,
    location: str,
    cli_path: str | None,
    hook_detail: str,
    policy_hook_verified: bool = False,
    extra: list[StatusRow] | None = None,
) -> list[StatusRow]:
    state = load_state(paths)
    rec = state.record_for(spec.key) if state else None
    installed = bool(rec and rec.backup_id)
    hook_present = bool(scope_commands(paths, spec))
    wrap_on = bool(rec and rec.wrap_shell_via_scope_run)
    aid = spec.adapter
    if hook_present and policy_hook_verified:
        policy_hook_label = CoverageLabel.ENFORCED_VERIFIED
    elif hook_present:
        policy_hook_label = CoverageLabel.CONFIGURED_UNVERIFIED
    else:
        policy_hook_label = CoverageLabel.UNSUPPORTED

    rows = [
        StatusRow(
            capability=f"{display_name} detected",
            agent=CoverageLabel.CONFIGURED_UNVERIFIED if present else CoverageLabel.FAILED,
            hook=CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=f"{location}; {cli_name}={cli_path or 'not on PATH'}",
            adapter=aid,
        ),
        StatusRow(
            capability="Scope profile installed",
            agent=CoverageLabel.CONFIGURED_UNVERIFIED if installed else CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.CONFIGURED_UNVERIFIED if hook_present else CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=(
                f"backup={rec.backup_id}"
                if rec and rec.backup_id
                else f"run: scope setup --adapter {setup_name}"
            ),
            adapter=aid,
        ),
        StatusRow(
            capability="PreToolUse policy hook",
            agent=CoverageLabel.ADVISORY,
            hook=policy_hook_label,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=hook_detail if hook_present else "no Scope PreToolUse hook",
            adapter=aid,
        ),
        StatusRow(
            capability="Shell wrap via scope run",
            agent=CoverageLabel.ADVISORY if wrap_on else CoverageLabel.UNSUPPORTED,
            hook=CoverageLabel.CONFIGURED_UNVERIFIED if wrap_on else CoverageLabel.UNSUPPORTED,
            os_enforced=CoverageLabel.UNSUPPORTED,
            detail=(
                "Deny unwrapped shell until `scope run -w <ws> -- /bin/bash -c …`"
                if wrap_on
                else f"opt-in: scope setup --adapter {setup_name} --wrap-shell"
            ),
            adapter=aid,
        ),
    ]
    return [*rows, *(extra or [])]
