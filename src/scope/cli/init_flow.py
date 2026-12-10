"""Interactive first-run (`scope init`) — detect, setup, bar, verify, success.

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
from scope.adapters.cline.detect import detect_cline
from scope.adapters.codex.detect import detect_codex
from scope.adapters.copilot.detect import detect_copilot
from scope.adapters.cursor.detect import detect_cursor
from scope.adapters.devin.detect import detect_devin
from scope.adapters.gemini_cli.detect import detect_gemini
from scope.adapters.kiro.detect import detect_kiro
from scope.config.paths import ScopePaths
from scope.config.profiles import DEFAULT_PROFILE, ProfileName

# On an empty machine `init -y` prepares only these; the file-hook agents are
# installed only when detected, so Scope never invents ~/.kiro or ~/.gemini.
DEFAULT_FALLBACK_ADAPTERS = frozenset(
    {AdapterId.CURSOR, AdapterId.CLAUDE_CODE, AdapterId.CODEX}
)


@dataclass(frozen=True)
class DetectedAgent:
    adapter: AdapterId
    present: bool
    detail: str


def detect_agents(paths: ScopePaths) -> list[DetectedAgent]:
    cursor = detect_cursor(paths)
    claude = detect_claude(paths)
    codex = detect_codex(paths)
    devin = detect_devin(paths)
    cline = detect_cline(paths)
    gemini = detect_gemini(paths)
    copilot = detect_copilot(paths)
    kiro = detect_kiro(paths)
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
        DetectedAgent(
            AdapterId.DEVIN,
            devin.present,
            f"{devin.user_dir}; cli={'yes' if devin.cli_path else 'no'}",
        ),
        DetectedAgent(
            AdapterId.CLINE,
            cline.present,
            f"{cline.user_dir}; cli={'yes' if cline.cli_path else 'no'}",
        ),
        DetectedAgent(
            AdapterId.GEMINI_CLI,
            gemini.present,
            f"{gemini.user_dir}; cli={'yes' if gemini.cli_path else 'no'}",
        ),
        DetectedAgent(
            AdapterId.COPILOT,
            copilot.present,
            f"{copilot.user_dir}; cli={'yes' if copilot.cli_path else 'no'}",
        ),
        DetectedAgent(
            AdapterId.KIRO,
            kiro.present,
            f"{kiro.user_dir}; cli={'yes' if kiro.cli_path else 'no'}",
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
        # Empty machine / fake HOME: prepare the original three (create config dirs).
        return [item.adapter for item in detected if item.adapter in DEFAULT_FALLBACK_ADAPTERS]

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


def _one_next_step(
    results: list[ApplyResult],
    *,
    verify_ok: bool,
    on_macos: bool,
    codex_trusted: bool = False,
) -> str:
    """Single highest-priority tip after init."""
    if any(r.adapter == AdapterId.CODEX for r in results) and not codex_trusted:
        return (
            "Trust Codex hooks: scope setup --adapter codex --trust-codex-hooks "
            "(or /hooks → Scope guard)."
        )
    if any(r.adapter == AdapterId.CLINE for r in results):
        return "In Cline's VS Code extension, check 'Enable Hooks' (CLI hooks work as-is)."
    if not verify_ok:
        return "Run scope doctor, then scope verify again."
    if not on_macos:
        return "Run scope watch for a live protection feed."
    return "Open your agent and keep coding — Scope is on guard."


def _maybe_trust_codex(
    paths: ScopePaths,
    results: list[ApplyResult],
    *,
    trust_codex_hooks: bool,
    assume_yes: bool,
) -> bool:
    """Offer/record Codex hook trust after Codex was applied. Returns True if trusted."""
    if not any(r.adapter == AdapterId.CODEX for r in results):
        return False

    from scope.adapters.codex.detect import detect_codex
    from scope.adapters.codex.trust import (
        CodexHookTrustStatus,
        format_trust_consent_lines,
        inspect_codex_hook_trust,
        write_scope_hook_trust,
    )

    layout = detect_codex(paths)
    report = inspect_codex_hook_trust(
        hooks_path=layout.hooks_path, config_path=layout.config_path
    )
    if report.status == CodexHookTrustStatus.ABSENT:
        return False
    if report.status == CodexHookTrustStatus.TRUSTED:
        typer.echo("Codex Scope hook already trusted.")
        return True

    # Non-interactive: only trust when the explicit flag is set (-y alone is not consent).
    if assume_yes and not trust_codex_hooks:
        for line in format_trust_consent_lines(report):
            typer.secho(line, fg=typer.colors.YELLOW)
        typer.secho(
            "Skipped recording trust (pass --trust-codex-hooks for non-interactive consent).",
            fg=typer.colors.YELLOW,
        )
        return False

    for line in format_trust_consent_lines(report):
        typer.echo(line)

    if trust_codex_hooks:
        do_trust = True
    else:
        do_trust = _confirm(
            "Record Codex trust for this Scope hook now?",
            default_yes=False,
            assume_yes=False,
        )
    if not do_trust:
        typer.secho(
            "Left untrusted — Codex will skip the Scope hook until trusted.",
            fg=typer.colors.YELLOW,
        )
        return False

    updated = write_scope_hook_trust(
        hooks_path=layout.hooks_path, config_path=layout.config_path
    )
    if updated.status == CodexHookTrustStatus.TRUSTED:
        typer.secho(
            f"Recorded Codex hook trust ({updated.current_hash}).",
            fg=typer.colors.GREEN,
        )
        return True
    typer.secho(f"Trust write failed: {updated.detail}", fg=typer.colors.RED, err=True)
    return False


def _run_default_verify(paths: ScopePaths) -> bool:
    """Run the default OS verify scenario; return True when all outcomes pass."""
    from scope.activity.recorder import ActivityRecorder
    from scope.core.models import EvidenceKind
    from scope.enforcement.probes import save_probe_results
    from scope.verification.scenarios import (
        list_scenario_specs,
        results_to_probe_list,
        run_scenario,
        save_last_scenario_run,
    )

    specs = list_scenario_specs(user_dir=paths.scenarios_dir)
    selected = [s for s in specs if s.name == "default"] or specs[:1]
    if not selected:
        typer.echo("No verify scenarios available.")
        return True
    results = []
    all_ok = True
    for spec in selected:
        result = run_scenario(spec)
        results.append(result)
        flag = "PASS" if result.ok else "FAIL"
        typer.echo(f"verify {result.name}: {flag}")
        all_ok = all_ok and result.ok
    save_probe_results(paths, results_to_probe_list(results))
    save_last_scenario_run(paths.scope_home / "last_scenarios.json", results)
    for result in results:
        for item in result.outcomes:
            ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
                "os_verify",
                evidence=EvidenceKind.OBSERVED,
                scenario=result.name,
                name=item.name,
                ok=item.ok,
                backend=item.backend,
                detail=item.detail,
            )
    return all_ok


def _maybe_setup_scopebar(
    paths: ScopePaths,
    *,
    assume_yes: bool,
    no_bar: bool,
) -> None:
    from scope.bar.client import discover_app, is_macos, launch_app
    from scope.config.install_stamp import write_stamp

    if no_bar or not is_macos():
        if not is_macos() and not no_bar:
            typer.echo(
                "Menu bar app is macOS-only — use `scope watch` for a live feed."
            )
        app = discover_app(paths) if is_macos() else None
        write_stamp(paths, app=app)
        return

    app = discover_app(paths)
    write_stamp(paths, app=app)
    if app is None:
        typer.echo(
            "ScopeBar.app not found — skip menu bar setup "
            "(install via brew, or set SCOPE_BAR_APP)."
        )
        return

    typer.echo(f"Found ScopeBar at {app}")
    do_launch = _confirm(
        "Launch ScopeBar now?",
        default_yes=True,
        assume_yes=assume_yes,
    )
    do_login = _confirm(
        "Start ScopeBar at login?",
        default_yes=True,
        assume_yes=assume_yes,
    )
    if not do_launch and not do_login:
        return
    result = launch_app(app, register_login=do_login)
    if result.ok:
        if do_login:
            typer.echo("ScopeBar launched (login item requested).")
        else:
            typer.echo("ScopeBar launched.")
    else:
        typer.secho(
            f"Could not launch ScopeBar: {result.detail}",
            fg=typer.colors.YELLOW,
            err=True,
        )


def run_init(
    paths: ScopePaths,
    *,
    profile: ProfileName = DEFAULT_PROFILE,
    assume_yes: bool = False,
    no_bar: bool = False,
    wrap_shell: bool = False,
    rebuild_runtime: bool = False,
    trust_codex_hooks: bool = False,
    apply_one,
) -> list[ApplyResult]:
    """Interactive first-run. ``apply_one`` is cli.main._apply_one_adapter."""
    from scope.bar.client import is_macos
    from scope.ui.render_init import render_init_success

    paths.ensure()
    detected = detect_agents(paths)
    targets = choose_adapters(detected, assume_yes=assume_yes)
    if not targets:
        typer.secho("Nothing selected — no changes made.", fg=typer.colors.YELLOW)
        return []

    results: list[ApplyResult] = []
    for aid in targets:
        # Defer Codex trust to the consent step below (unless non-interactive flag).
        result = apply_one(
            paths,
            aid,
            profile,
            project=None,
            create_cursor_dir=True,
            create_config_dir=True,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            trust_codex_hooks=False,
        )
        results.append(result)

    codex_trusted = _maybe_trust_codex(
        paths,
        results,
        trust_codex_hooks=trust_codex_hooks,
        assume_yes=assume_yes,
    )

    from scope.adapters.cursor.runtime import runtime_cli_version_mismatch

    mismatch = runtime_cli_version_mismatch(paths)
    if mismatch:
        typer.secho(mismatch, fg=typer.colors.RED, err=True)

    _maybe_setup_scopebar(paths, assume_yes=assume_yes, no_bar=no_bar)

    typer.echo("")
    typer.echo("Running scope verify…")
    verify_ok = _run_default_verify(paths)
    if not verify_ok:
        typer.secho(
            "Verify reported failures — see scope doctor.",
            fg=typer.colors.YELLOW,
        )

    from scope.hardening.alerts import clear_python_missing_alert
    from scope.hardening.integrity import record_integrity
    from scope.hardening.permissions import harden_scope_tree

    harden_scope_tree(paths)
    clear_python_missing_alert(paths)
    record_integrity(paths)

    next_step = _one_next_step(
        results,
        verify_ok=verify_ok,
        on_macos=is_macos(),
        codex_trusted=codex_trusted,
    )
    typer.echo("")
    render_init_success(results, next_step=next_step)

    if mismatch:
        typer.secho(mismatch, fg=typer.colors.RED, err=True)
    return results
