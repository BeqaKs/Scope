"""OpenClaw-inspired install wizard for ``scope init`` (simpler, local-only).

Flow (interactive TTY):
  1. Welcome + environment checks
  2. Detect agents → multiselect
  3. Policy preset
  4. Codex trust consent (when Codex selected; applied after write)
  5. ScopeBar launch / login-item (macOS)
  6. Review plan — nothing written until confirmed
  7. Apply with spinners
  8. Summary + undo steps

``--yes`` / ``--non-interactive`` skips prompts. Without a TTY, interactive mode
falls back to a clear error unless non-interactive flags are set. ``-y`` alone
never records Codex trust (needs ``--trust-codex-hooks``).
"""

from __future__ import annotations

import platform
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import typer
from rich.console import Console
from rich.status import Status

from scope.adapters.base import (
    ADAPTER_DISPLAY_NAMES,
    AdapterId,
    ApplyResult,
)
from scope.cli.init_flow import (
    DEFAULT_FALLBACK_ADAPTERS,
    DetectedAgent,
    _one_next_step,
    _run_default_verify,
    detect_agents,
)
from scope.config.paths import ScopePaths
from scope.config.profiles import DEFAULT_PROFILE, ProfileName, list_profiles
from scope.ui.console import get_console, use_color
from scope.ui.render_wizard import (
    render_wizard_review,
    render_wizard_summary,
    render_wizard_welcome,
)


@dataclass(frozen=True)
class EnvCheck:
    name: str
    ok: bool
    detail: str


@dataclass
class WizardPlan:
    adapters: list[AdapterId]
    profile: ProfileName = DEFAULT_PROFILE
    trust_codex: bool = False
    launch_bar: bool = False
    login_bar: bool = False
    wrap_shell: bool = False
    rebuild_runtime: bool = False
    no_bar: bool = False
    detected: list[DetectedAgent] = field(default_factory=list)
    env_checks: list[EnvCheck] = field(default_factory=list)


def stdin_is_tty() -> bool:
    return bool(getattr(sys.stdin, "isatty", lambda: False)())


def stdout_is_tty() -> bool:
    return bool(getattr(sys.stdout, "isatty", lambda: False)())


def interactive_available() -> bool:
    return stdin_is_tty() and stdout_is_tty()


def collect_env_checks(paths: ScopePaths) -> list[EnvCheck]:
    """Lightweight preflight shown on the welcome screen."""
    checks: list[EnvCheck] = []
    py = sys.version_info
    py_ok = py >= (3, 11)
    checks.append(
        EnvCheck(
            "Python",
            py_ok,
            f"{py.major}.{py.minor}.{py.micro}"
            + ("" if py_ok else " (need ≥3.11)"),
        )
    )
    system = platform.system() or "unknown"
    checks.append(
        EnvCheck(
            "Platform",
            system in {"Darwin", "Linux"},
            f"{system} {platform.machine() or ''}".strip(),
        )
    )
    home = paths.home
    home_ok = False
    home_detail = str(home)
    try:
        home.mkdir(parents=True, exist_ok=True)
        probe = home / ".scope-wizard-write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        home_ok = True
        home_detail = f"writable ({home})"
    except OSError as exc:
        home_detail = f"not writable ({home}): {exc}"
    checks.append(EnvCheck("Home", home_ok, home_detail))

    tty = interactive_available()
    checks.append(
        EnvCheck(
            "Terminal",
            True,  # informational — non-TTY is handled by fallback, not a hard fail
            "interactive TTY" if tty else "no TTY (use --yes / --non-interactive)",
        )
    )
    return checks


def _confirm(prompt: str, *, default_yes: bool, assume_yes: bool) -> bool:
    if assume_yes:
        return default_yes
    suffix = " [Y/n] " if default_yes else " [y/N] "
    raw = typer.prompt(prompt + suffix, default="y" if default_yes else "n")
    text = str(raw).strip().lower()
    if not text:
        return default_yes
    return text in {"y", "yes"}


def _echo(msg: str = "", *, err: bool = False) -> None:
    typer.echo(msg, err=err)


def _select_profile(
    *,
    assume_yes: bool,
    profile: ProfileName,
) -> ProfileName:
    if assume_yes:
        return profile
    options = list(list_profiles())
    names = [item.name for item in options]
    if profile not in names:
        profile = DEFAULT_PROFILE
    _echo("Policy preset:")
    for i, item in enumerate(options, start=1):
        mark = " (default)" if item.name == profile else ""
        _echo(f"  {i}) {item.name.value}{mark}")
        _echo(f"      {item.summary}")
    default_num = str(names.index(profile) + 1)
    while True:
        raw = typer.prompt(
            "Choose preset number",
            default=default_num,
        )
        text = str(raw).strip()
        if not text:
            return profile
        try:
            idx = int(text)
            if 1 <= idx <= len(options):
                return options[idx - 1].name
        except ValueError:
            pass
        lowered = text.lower()
        for item in options:
            if lowered == item.name.value:
                return item.name
        _echo(
            f"Unrecognized choice — enter 1–{len(options)}, "
            f"or a name ({', '.join(n.value for n in names)})."
        )


def choose_adapters_multiselect(
    detected: Sequence[DetectedAgent],
    *,
    assume_yes: bool,
) -> list[AdapterId]:
    """Multiselect agents. Defaults: detected present, or fallback trio when empty."""
    if assume_yes:
        present = [item.adapter for item in detected if item.present]
        if present:
            return present
        return [
            item.adapter
            for item in detected
            if item.adapter in DEFAULT_FALLBACK_ADAPTERS
        ]

    defaults = {item.adapter for item in detected if item.present}
    if not defaults:
        defaults = set(DEFAULT_FALLBACK_ADAPTERS)

    _echo("Agents (multiselect — comma-separated numbers, Enter = defaults):")
    for i, item in enumerate(detected, start=1):
        name = ADAPTER_DISPLAY_NAMES[item.adapter]
        flag = "found" if item.present else "not found"
        selected = "x" if item.adapter in defaults else " "
        _echo(f"  {i}) [{selected}] {name} — {flag} ({item.detail})")
    _echo("  Tips: 'all', 'none', or e.g. 1,3,5")

    raw = typer.prompt("Protect which agents?", default="")
    text = str(raw).strip().lower()
    if not text:
        return [item.adapter for item in detected if item.adapter in defaults]
    if text in {"all", "a", "*"}:
        return [item.adapter for item in detected]
    if text in {"none", "n", "-"}:
        return []

    chosen: list[AdapterId] = []
    seen: set[AdapterId] = set()
    for part in text.replace(" ", ",").split(","):
        token = part.strip()
        if not token:
            continue
        try:
            idx = int(token)
        except ValueError:
            # Allow adapter value / display name fragments
            matched = None
            for item in detected:
                aid = item.adapter
                name = ADAPTER_DISPLAY_NAMES[aid].lower()
                if token in {aid.value, name, name.replace(" ", "-")}:
                    matched = aid
                    break
            if matched is None:
                _echo(f"  Skipping unknown token: {token}")
                continue
            if matched not in seen:
                chosen.append(matched)
                seen.add(matched)
            continue
        if not (1 <= idx <= len(detected)):
            _echo(f"  Skipping out-of-range: {idx}")
            continue
        aid = detected[idx - 1].adapter
        if aid not in seen:
            chosen.append(aid)
            seen.add(aid)
    return chosen


def _spinner(console: Console, label: str, *, enabled: bool) -> Status | None:
    if not enabled:
        _echo(f"… {label}")
        return None
    return console.status(f"[bold]{label}[/bold]", spinner="dots")


def build_noninteractive_plan(
    paths: ScopePaths,
    *,
    profile: ProfileName,
    trust_codex_hooks: bool,
    no_bar: bool,
    wrap_shell: bool,
    rebuild_runtime: bool,
) -> WizardPlan:
    env_checks = collect_env_checks(paths)
    detected = detect_agents(paths)
    _echo("Detected agents:")
    for item in detected:
        flag = "found" if item.present else "not found"
        name = ADAPTER_DISPLAY_NAMES[item.adapter]
        _echo(f"  - {name}: {flag} ({item.detail})")
    from scope.adapters.candidates import detect_unprotected_agents

    for agent in detect_unprotected_agents(paths):
        typer.secho(
            f"  ! {agent.display_name}: {agent.detail}",
            fg=typer.colors.YELLOW,
        )
    adapters = choose_adapters_multiselect(detected, assume_yes=True)
    from scope.bar.client import is_macos

    on_mac = is_macos() and not no_bar
    return WizardPlan(
        adapters=adapters,
        profile=profile,
        trust_codex=bool(trust_codex_hooks),
        launch_bar=on_mac,
        login_bar=on_mac,
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        no_bar=no_bar or not is_macos(),
        detected=list(detected),
        env_checks=env_checks,
    )


def collect_interactive_plan(
    paths: ScopePaths,
    *,
    profile: ProfileName,
    trust_codex_hooks: bool,
    no_bar: bool,
    wrap_shell: bool,
    rebuild_runtime: bool,
    console: Console | None = None,
) -> WizardPlan | None:
    """Walk welcome → detect → multiselect → profile → trust → bar → review."""
    from scope.bar.client import discover_app, is_macos

    con = console or get_console()
    env_checks = collect_env_checks(paths)
    render_wizard_welcome(env_checks, console=con)
    if not _confirm("Continue with setup?", default_yes=True, assume_yes=False):
        _echo("Cancelled — nothing changed.")
        return None

    spin = _spinner(con, "Detecting agents…", enabled=use_color())
    if spin is not None:
        spin.start()
    try:
        detected = detect_agents(paths)
        from scope.adapters.candidates import detect_unprotected_agents

        unprotected = detect_unprotected_agents(paths)
    finally:
        if spin is not None:
            spin.stop()
    for agent in unprotected:
        typer.secho(
            f"  ! {agent.display_name}: {agent.detail}",
            fg=typer.colors.YELLOW,
        )

    adapters = choose_adapters_multiselect(detected, assume_yes=False)
    if not adapters:
        _echo("Nothing selected — no changes made.")
        return None

    chosen_profile = _select_profile(assume_yes=False, profile=profile)

    trust_codex = False
    if AdapterId.CODEX in adapters:
        _echo("")
        _echo("Codex leaves unmanaged hooks inactive until trusted.")
        _echo(
            "Scope can record the same hooks.state entry Codex's /hooks UI writes,"
            " after hooks are installed."
        )
        if trust_codex_hooks:
            trust_codex = True
            _echo("Will record Codex trust (--trust-codex-hooks).")
        else:
            trust_codex = _confirm(
                "Record Codex trust for the Scope hook after install?",
                default_yes=False,
                assume_yes=False,
            )

    launch_bar = False
    login_bar = False
    bar_skipped = no_bar or not is_macos()
    if not bar_skipped:
        app = discover_app(paths)
        if app is None:
            _echo(
                "ScopeBar.app not found — skip menu bar setup "
                "(install via brew, or set SCOPE_BAR_APP)."
            )
            bar_skipped = True
        else:
            _echo(f"Found ScopeBar at {app}")
            launch_bar = _confirm(
                "Launch ScopeBar now?",
                default_yes=True,
                assume_yes=False,
            )
            login_bar = _confirm(
                "Start ScopeBar at login?",
                default_yes=True,
                assume_yes=False,
            )

    plan = WizardPlan(
        adapters=adapters,
        profile=chosen_profile,
        trust_codex=trust_codex,
        launch_bar=launch_bar,
        login_bar=login_bar,
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        no_bar=bar_skipped,
        detected=list(detected),
        env_checks=env_checks,
    )
    render_wizard_review(plan, console=con)
    if not _confirm("Apply this plan?", default_yes=True, assume_yes=False):
        _echo("Cancelled — nothing written.")
        return None
    return plan


def _apply_trust_after_codex(
    paths: ScopePaths,
    results: list[ApplyResult],
    *,
    trust_codex: bool,
    assume_yes: bool,
) -> bool:
    """Record Codex trust when planned. Returns True if trusted afterward."""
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
        _echo("Codex Scope hook already trusted.")
        return True

    if not trust_codex:
        for line in format_trust_consent_lines(report):
            typer.secho(line, fg=typer.colors.YELLOW)
        if assume_yes:
            typer.secho(
                "Skipped recording trust "
                "(pass --trust-codex-hooks for non-interactive consent).",
                fg=typer.colors.YELLOW,
            )
        else:
            typer.secho(
                "Left untrusted — Codex will skip the Scope hook until trusted.",
                fg=typer.colors.YELLOW,
            )
        return False

    for line in format_trust_consent_lines(report):
        _echo(line)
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


def _apply_scopebar(paths: ScopePaths, plan: WizardPlan) -> None:
    from scope.bar.client import discover_app, is_macos, launch_app
    from scope.config.install_stamp import write_stamp

    if plan.no_bar or not is_macos():
        if not is_macos() and not plan.no_bar:
            _echo("Menu bar app is macOS-only — use `scope watch` for a live feed.")
        app = discover_app(paths) if is_macos() else None
        write_stamp(paths, app=app)
        return

    app = discover_app(paths)
    write_stamp(paths, app=app)
    if app is None:
        _echo(
            "ScopeBar.app not found — skip menu bar setup "
            "(install via brew, or set SCOPE_BAR_APP)."
        )
        return
    _echo(f"Found ScopeBar at {app}")
    if not plan.launch_bar and not plan.login_bar:
        return
    result = launch_app(app, register_login=plan.login_bar)
    if result.ok:
        if plan.login_bar:
            _echo("ScopeBar launched (login item requested).")
        else:
            _echo("ScopeBar launched.")
    else:
        typer.secho(
            f"Could not launch ScopeBar: {result.detail}",
            fg=typer.colors.YELLOW,
            err=True,
        )


def apply_plan(
    paths: ScopePaths,
    plan: WizardPlan,
    *,
    assume_yes: bool,
    apply_one: Callable[..., ApplyResult],
    console: Console | None = None,
    run_verify: bool = True,
) -> list[ApplyResult]:
    """Write hooks / trust / bar according to a confirmed plan."""
    from scope.bar.client import is_macos
    from scope.hardening.alerts import clear_python_missing_alert
    from scope.hardening.integrity import record_integrity
    from scope.hardening.permissions import harden_scope_tree
    from scope.ui.render_init import render_init_success

    con = console or get_console()
    paths.ensure()
    results: list[ApplyResult] = []
    colored = use_color()

    for aid in plan.adapters:
        name = ADAPTER_DISPLAY_NAMES[aid]
        spin = _spinner(con, f"Installing {name}…", enabled=colored)
        if spin is not None:
            spin.start()
        try:
            result = apply_one(
                paths,
                aid,
                plan.profile,
                project=None,
                create_cursor_dir=True,
                create_config_dir=True,
                wrap_shell=plan.wrap_shell,
                rebuild_runtime=plan.rebuild_runtime,
                trust_codex_hooks=False,
            )
        finally:
            if spin is not None:
                spin.stop()
        results.append(result)
        _echo(f"✓ {name} · backup {result.backup_id}")

    spin = _spinner(con, "Recording Codex trust…" if plan.trust_codex else "Checking Codex trust…", enabled=colored and any(r.adapter == AdapterId.CODEX for r in results))
    if spin is not None:
        spin.start()
    try:
        codex_trusted = _apply_trust_after_codex(
            paths,
            results,
            trust_codex=plan.trust_codex,
            assume_yes=assume_yes,
        )
    finally:
        if spin is not None:
            spin.stop()

    from scope.adapters.cursor.runtime import runtime_cli_version_mismatch

    mismatch = runtime_cli_version_mismatch(paths)
    if mismatch:
        typer.secho(mismatch, fg=typer.colors.RED, err=True)

    _apply_scopebar(paths, plan)

    verify_ok = True
    if run_verify:
        _echo("")
        spin = _spinner(con, "Running scope verify…", enabled=colored)
        if spin is not None:
            spin.start()
        try:
            verify_ok = _run_default_verify(paths)
        finally:
            if spin is not None:
                spin.stop()
        if not verify_ok:
            typer.secho(
                "Verify reported failures — see scope doctor.",
                fg=typer.colors.YELLOW,
            )

    from scope.hardening.leftover_guard import cleanup_leftovers_and_report

    for note in cleanup_leftovers_and_report(paths):
        typer.echo(f"  · {note}")
    harden_scope_tree(paths)
    clear_python_missing_alert(paths)
    record_integrity(paths)

    next_step = _one_next_step(
        results,
        verify_ok=verify_ok,
        on_macos=is_macos(),
        codex_trusted=codex_trusted,
    )
    _echo("")
    render_init_success(results, next_step=next_step, console=con)
    render_wizard_summary(
        plan,
        results,
        codex_trusted=codex_trusted,
        verify_ok=verify_ok,
        console=con,
    )
    if mismatch:
        typer.secho(mismatch, fg=typer.colors.RED, err=True)
    return results


def run_wizard(
    paths: ScopePaths,
    *,
    profile: ProfileName = DEFAULT_PROFILE,
    assume_yes: bool = False,
    no_bar: bool = False,
    wrap_shell: bool = False,
    rebuild_runtime: bool = False,
    trust_codex_hooks: bool = False,
    apply_one: Callable[..., ApplyResult],
    console: Console | None = None,
) -> list[ApplyResult]:
    """Entry used by ``scope init`` / ``scope setup --interactive``."""
    if assume_yes:
        plan = build_noninteractive_plan(
            paths,
            profile=profile,
            trust_codex_hooks=trust_codex_hooks,
            no_bar=no_bar,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
        )
        if not plan.adapters:
            typer.secho("Nothing selected — no changes made.", fg=typer.colors.YELLOW)
            return []
        # Non-interactive still shows a compact review for logs/CI.
        render_wizard_review(plan, console=console or get_console())
        return apply_plan(
            paths,
            plan,
            assume_yes=True,
            apply_one=apply_one,
            console=console,
        )

    if not interactive_available():
        typer.secho(
            "No interactive TTY. Re-run with --yes / --non-interactive "
            "(add --trust-codex-hooks to consent to Codex trust).",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    plan = collect_interactive_plan(
        paths,
        profile=profile,
        trust_codex_hooks=trust_codex_hooks,
        no_bar=no_bar,
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        console=console,
    )
    if plan is None:
        return []
    return apply_plan(
        paths,
        plan,
        assume_yes=False,
        apply_one=apply_one,
        console=console,
    )


def undo_steps_for(results: Sequence[ApplyResult]) -> list[str]:
    """Human undo hints shown on the final summary."""
    lines = [
        "scope uninstall --adapter all -y",
    ]
    if results:
        ids = ", ".join(sorted({r.backup_id for r in results if r.backup_id}))
        if ids:
            lines.append(f"# backups kept under ~/.scope/backups/ ({ids})")
    lines.append("scope doctor   # confirm shields after undo")
    return lines
