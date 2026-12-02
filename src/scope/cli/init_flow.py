"""Interactive first-run (`scope init`) — detect agents, setup, doctor.

Reuses adapter apply/uninstall; does not duplicate merge/rollback logic.
"""

from __future__ import annotations

from dataclasses import dataclass

import typer

from scope.adapters.base import (
    ADAPTER_DISPLAY_NAMES,
    AdapterId,
    ApplyResult,
)
from scope.adapters.claude_code.detect import detect_claude
from scope.adapters.codex.detect import detect_codex
from scope.adapters.cursor.detect import detect_cursor
from scope.config.paths import ScopePaths
from scope.config.profiles import DEFAULT_PROFILE, ProfileName
from scope.core.labels import CoverageLabel


@dataclass(frozen=True)
class DetectedAgent:
    adapter: AdapterId
    present: bool
    detail: str


def detect_agents(paths: ScopePaths) -> list[DetectedAgent]:
    cursor = detect_cursor(paths)
    claude = detect_claude(paths)
    codex = detect_codex(paths)
    return [
        DetectedAgent(
            AdapterId.CURSOR,
            cursor.present,
            str(cursor.user_dir),
        ),
        DetectedAgent(
            AdapterId.CLAUDE_CODE,
            claude.present,
            f"{claude.user_dir}; cli={'yes' if claude.cli_path else 'no'}",
        ),
        DetectedAgent(
            AdapterId.CODEX,
            codex.present,
            f"{codex.user_dir}; cli={'yes' if codex.has_cli else 'no'}; "
            f"app={'yes' if codex.has_app else 'no'}",
        ),
    ]


def _confirm(prompt: str, *, default_yes: bool, assume_yes: bool) -> bool:
    if assume_yes:
        return default_yes
    suffix = " [Y/n] " if default_yes else " [y/N] "
    raw = typer.prompt(prompt + suffix, default="y" if default_yes else "n")
    text = str(raw).strip().lower()
    if not text:
        return default_yes
    return text in {"y", "yes"}


def choose_adapters(
    detected: list[DetectedAgent],
    *,
    assume_yes: bool,
) -> list[AdapterId]:
    typer.echo("Detected agents:")
    for item in detected:
        flag = "found" if item.present else "not found"
        name = ADAPTER_DISPLAY_NAMES[item.adapter]
        typer.echo(f"  - {name}: {flag} ({item.detail})")

    if assume_yes:
        present = [item.adapter for item in detected if item.present]
        if present:
            return present
        # Empty machine / fake HOME: prepare all adapters (create config dirs).
        return [item.adapter for item in detected]

    chosen: list[AdapterId] = []
    for item in detected:
        name = ADAPTER_DISPLAY_NAMES[item.adapter]
        default = item.present
        if _confirm(
            f"Install Scope hooks/config for {name}?",
            default_yes=default,
            assume_yes=False,
        ):
            chosen.append(item.adapter)
    return chosen


def run_init(
    paths: ScopePaths,
    *,
    profile: ProfileName = DEFAULT_PROFILE,
    assume_yes: bool = False,
    wrap_shell: bool = False,
    rebuild_runtime: bool = False,
    apply_one,
) -> list[ApplyResult]:
    """Interactive first-run. ``apply_one`` is cli.main._apply_one_adapter."""
    paths.ensure()
    detected = detect_agents(paths)
    targets = choose_adapters(detected, assume_yes=assume_yes)
    if not targets:
        typer.secho("Nothing selected — no changes made.", fg=typer.colors.YELLOW)
        return []

    results: list[ApplyResult] = []
    for aid in targets:
        result = apply_one(
            paths,
            aid,
            profile,
            project=None,
            create_cursor_dir=True,
            create_config_dir=True,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
        )
        results.append(result)

    from scope.adapters.cursor.runtime import runtime_cli_version_mismatch

    mismatch = runtime_cli_version_mismatch(paths)
    if mismatch:
        typer.secho(mismatch, fg=typer.colors.RED, err=True)

    if any(r.adapter == AdapterId.CODEX for r in results):
        from scope.adapters.codex.trust import TRUST_NEXT_STEPS

        typer.echo("")
        for line in TRUST_NEXT_STEPS:
            typer.secho(line, fg=typer.colors.YELLOW)

    typer.echo("")
    typer.echo("Running scope doctor…")
    from scope.verification.doctor import format_doctor, run_doctor

    checks = run_doctor(paths)
    typer.echo(format_doctor(checks))
    failed = [c for c in checks if c.label == CoverageLabel.FAILED]
    if failed:
        typer.secho(
            f"Doctor reported {len(failed)} failed check(s) "
            "(Codex hook trust INACTIVE until /hooks is normal).",
            fg=typer.colors.YELLOW,
        )
    else:
        typer.secho("Doctor: no failed checks.", fg=typer.colors.GREEN)
    if mismatch:
        typer.secho(mismatch, fg=typer.colors.RED, err=True)
    typer.echo("Next: scope status && scope activity --min-severity medium")
    return results
