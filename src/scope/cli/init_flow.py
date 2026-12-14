"""Interactive first-run (`scope init`) — detect, setup, bar, verify, success.

Reuses adapter apply/uninstall; does not duplicate merge/rollback logic.
"""

from __future__ import annotations

from dataclasses import dataclass

import typer

from scope.adapters.antigravity.detect import detect_antigravity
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
    antigravity = detect_antigravity(paths)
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
            AdapterId.ANTIGRAVITY,
            antigravity.present,
            f"{antigravity.app_data_dir}; cli={'yes' if antigravity.cli_path else 'no'}",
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


def choose_adapters(
    detected: list[DetectedAgent],
    *,
    assume_yes: bool,
) -> list[AdapterId]:
    """Select agents — multiselect wizard path (keeps legacy test entrypoint)."""
    from scope.cli.wizard import choose_adapters_multiselect

    if not assume_yes:
        typer.echo("Detected agents:")
        for item in detected:
            flag = "found" if item.present else "not found"
            name = ADAPTER_DISPLAY_NAMES[item.adapter]
            typer.echo(f"  - {name}: {flag} ({item.detail})")
    return choose_adapters_multiselect(detected, assume_yes=assume_yes)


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
    """First-run wizard. ``apply_one`` is cli.main._apply_one_adapter."""
    from scope.cli.wizard import run_wizard

    return run_wizard(
        paths,
        profile=profile,
        assume_yes=assume_yes,
        no_bar=no_bar,
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        trust_codex_hooks=trust_codex_hooks,
        apply_one=apply_one,
    )
