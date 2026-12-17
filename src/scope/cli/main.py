"""Typer CLI — setup | status | profile | rollback | uninstall | run | verify | activity | doctor | update | report."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from scope.adapters.base import (
    ADAPTER_DISPLAY_NAMES,
    AdapterId,
    ApplyResult,
    parse_adapter_id,
    parse_adapter_ids,
)
from scope.config.paths import ScopePaths, scope_paths
from scope.config.profiles import DEFAULT_PROFILE, ProfileName, get_profile, list_profiles
from scope.config.state import load_state

app = typer.Typer(
    name="scope",
    help="Scope — autonomy, within boundaries. Local AI coding-agent security companion.",
    no_args_is_help=True,
    add_completion=False,
)


def _install_cli_side_effects() -> None:
    from scope.cli.rules_cmd import register as register_rules_cmd

    register_rules_cmd(app)


_ERROR_FORMATTER_READY = False


def _ensure_error_formatter() -> None:
    global _ERROR_FORMATTER_READY
    if _ERROR_FORMATTER_READY:
        return
    from scope.ui.render_error import install_error_formatter

    install_error_formatter()
    _ERROR_FORMATTER_READY = True


_install_cli_side_effects()


def _paths():
    return scope_paths()


def _apply_one_adapter(
    paths: ScopePaths,
    aid: AdapterId,
    profile: ProfileName,
    *,
    project: Path | None,
    create_cursor_dir: bool,
    create_config_dir: bool,
    wrap_shell: bool | None,
    rebuild_runtime: bool,
    trust_codex_hooks: bool = False,
) -> ApplyResult:
    """Apply exactly one adapter — never fans out to others."""
    from scope.adapters.cursor.detect import detect_cursor
    from scope.adapters.registry import get_adapter

    adapter = get_adapter(aid)
    if aid == AdapterId.CURSOR:
        layout = detect_cursor(paths, project_dir=project)
        if not layout.present and not create_cursor_dir:
            raise FileNotFoundError(
                f"Cursor not detected at {paths.cursor_user_dir}. Open Cursor once, then retry."
            )
        return adapter.apply(
            paths,
            profile,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            create_config_dir=create_cursor_dir,
            project=project,
        )
    if aid == AdapterId.CODEX:
        from scope.adapters.codex.apply import apply_codex_profile

        return apply_codex_profile(
            paths,
            profile,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            create_config_dir=create_config_dir,
            trust_codex_hooks=trust_codex_hooks,
        )
    return adapter.apply(
        paths,
        profile,
        wrap_shell=wrap_shell,
        rebuild_runtime=rebuild_runtime,
        create_config_dir=create_config_dir,
        project=project,
    )


def _echo_apply_result(result: ApplyResult, *, wrap_shell: bool, rebuild_runtime: bool) -> None:
    typer.echo(f"Adapter:         {result.adapter.value}")
    typer.echo(f"Applied profile: {result.profile.value}")
    typer.echo(f"Backup id:       {result.backup_id}")
    typer.echo(f"Wrap shell:      {wrap_shell}")
    typer.echo(f"Rebuild runtime: {rebuild_runtime}")
    for path in result.wrote:
        typer.echo(f"Wrote:           {path}")
    for note in result.notes:
        typer.secho(f"Note: {note}", fg=typer.colors.YELLOW)
    if result.created_config_dir:
        typer.echo("Created:         adapter config directory")


def _version_flag(value: bool) -> None:
    if value:
        from scope import __version__

        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def _root(
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        help="Print version and exit.",
        callback=_version_flag,
        is_eager=True,
    ),
) -> None:
    """Scope CLI root."""
    _ensure_error_formatter()


@app.command("version")
def version_cmd() -> None:
    """Print Scope Guard version (same as ``scope --version`` / ``-V``)."""
    from scope import __version__

    typer.echo(__version__)


@app.command("init")
def init_cmd(
    profile: ProfileName = typer.Option(
        DEFAULT_PROFILE,
        "--profile",
        "-p",
        help="Autonomy profile to apply (default: balanced).",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="Non-interactive: install detected agents; accept ScopeBar launch/login on macOS.",
    ),
    non_interactive: bool = typer.Option(
        False,
        "--non-interactive",
        help="Alias for --yes (scripted / no-TTY installs).",
    ),
    no_bar: bool = typer.Option(
        False,
        "--no-bar",
        help="Skip ScopeBar discovery, launch, and login-item prompts.",
    ),
    wrap_shell: bool = typer.Option(
        False,
        "--wrap-shell/--no-wrap-shell",
        help="D017/D023: require shell under `scope run -w <workspace>` (deny otherwise).",
    ),
    rebuild_runtime: bool = typer.Option(
        False,
        "--rebuild-runtime/--no-rebuild-runtime",
        help="Force a full rebuild of ~/.scope/runtime.",
    ),
    trust_codex_hooks: bool = typer.Option(
        False,
        "--trust-codex-hooks/--no-trust-codex-hooks",
        help="Record Codex hooks.state trust for the Scope guard (explicit consent; "
        "required for non-interactive trust). Shows command+hash interactively.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Print per-adapter apply dump (Adapter/Backup/Wrote/Note) after the wizard.",
    ),
) -> None:
    """First-run wizard: welcome, detect, presets, consent, review, apply, summary."""
    from scope.cli.init_flow import run_init

    paths = _paths()
    try:
        results = run_init(
            paths,
            profile=profile,
            assume_yes=bool(yes or non_interactive),
            no_bar=no_bar,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            trust_codex_hooks=trust_codex_hooks,
            apply_one=_apply_one_adapter,
        )
    except (RuntimeError, FileNotFoundError, ValueError) as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    if not results:
        return
    # Wizard already prints Installed / Summary / Undo. Keep the per-adapter dump
    # behind --verbose; otherwise write a short log path for support.
    if verbose:
        for result in results:
            _echo_apply_result(result, wrap_shell=wrap_shell, rebuild_runtime=rebuild_runtime)
        return
    try:
        paths.ensure()
        log_path = paths.logs_dir / "last-init.txt"
        text_parts: list[str] = []
        for r in results:
            text_parts.extend(
                [
                    f"Adapter:         {r.adapter.value}",
                    f"Applied profile: {r.profile.value}",
                    f"Backup id:       {r.backup_id}",
                    *(f"Wrote:           {p}" for p in r.wrote),
                    *(f"Note: {n}" for n in r.notes),
                    "",
                ]
            )
        log_path.write_text("\n".join(text_parts), encoding="utf-8")
        typer.echo(f"Apply details: {log_path}  (or re-run with --verbose)")
    except OSError:
        pass


@app.command("setup")
def setup_cmd(
    profile: ProfileName = typer.Option(
        DEFAULT_PROFILE,
        "--profile",
        "-p",
        help="Autonomy profile to apply (default: balanced).",
    ),
    adapter: str = typer.Option(
        "cursor",
        "--adapter",
        "-a",
        help="Agent adapter: cursor | claude-code | codex | devin | cline | gemini | "
        "antigravity | copilot | kiro | all (default: cursor). Only the named adapter "
        "is modified unless `all`.",
    ),
    project: Path | None = typer.Option(
        None,
        "--project",
        help="Optional project directory (detects .cursor/; also wires "
        "Devin .devin/hooks.v1.json and Cline .clinerules/hooks/PreToolUse).",
    ),
    create_cursor_dir: bool = typer.Option(
        True,
        "--create-cursor-dir/--no-create-cursor-dir",
        help="Create ~/.cursor if missing (tests/fixtures).",
    ),
    create_config_dir: bool = typer.Option(
        True,
        "--create-config-dir/--no-create-config-dir",
        help="Create the agent's config dir (~/.claude, ~/.codex, ~/.gemini, …) if missing "
        "(tests/fixtures).",
    ),
    wrap_shell: bool = typer.Option(
        False,
        "--wrap-shell/--no-wrap-shell",
        help="D017/D023: require shell under `scope run -w <workspace>` (deny otherwise).",
    ),
    rebuild_runtime: bool = typer.Option(
        False,
        "--rebuild-runtime/--no-rebuild-runtime",
        help="Force a full rebuild of ~/.scope/runtime (default: reuse when stamp matches).",
    ),
    interactive: bool = typer.Option(
        False,
        "--interactive/--no-interactive",
        help="Same as `scope init` (detect agents, confirm, doctor).",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="With --interactive: non-interactive init (install detected agents).",
    ),
    non_interactive: bool = typer.Option(
        False,
        "--non-interactive",
        help="With --interactive: alias for --yes.",
    ),
    trust_codex_hooks: bool = typer.Option(
        False,
        "--trust-codex-hooks/--no-trust-codex-hooks",
        help="Record Codex hooks.state trust for the Scope guard (explicit consent). "
        "Without this flag, non-interactive setup leaves Codex hooks untrusted.",
    ),
) -> None:
    """Detect an agent, back up config, apply a profile (default Balanced)."""
    if interactive:
        init_cmd(
            profile=profile,
            yes=yes,
            non_interactive=non_interactive,
            no_bar=False,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
            trust_codex_hooks=trust_codex_hooks,
        )
        return

    paths = _paths()
    paths.ensure()
    try:
        targets = parse_adapter_ids(adapter)
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    try:
        results = [
            _apply_one_adapter(
                paths,
                aid,
                profile,
                project=project,
                create_cursor_dir=create_cursor_dir,
                create_config_dir=create_config_dir,
                wrap_shell=wrap_shell,
                rebuild_runtime=rebuild_runtime,
                trust_codex_hooks=trust_codex_hooks,
            )
            for aid in targets
        ]
    except (RuntimeError, FileNotFoundError, ValueError) as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    for result in results:
        _echo_apply_result(result, wrap_shell=wrap_shell, rebuild_runtime=rebuild_runtime)
    from scope.hardening.leftover_guard import cleanup_leftovers_and_report

    for note in cleanup_leftovers_and_report(paths):
        typer.echo(f"  · {note}")
    typer.echo("Next: scope status && scope verify && scope doctor")
    typer.secho(
        "Note: hooks call the policy engine (fail-closed). "
        "OS FS enforcement is via `scope run` / `scope verify` (Seatbelt/Landlock).",
        fg=typer.colors.YELLOW,
    )
    if any(r.adapter == AdapterId.CODEX for r in results) and not trust_codex_hooks:
        from scope.adapters.codex.trust import TRUST_NEXT_STEPS

        typer.echo("")
        for line in TRUST_NEXT_STEPS:
            typer.secho(line, fg=typer.colors.YELLOW)
    if any(r.adapter == AdapterId.CLINE for r in results):
        typer.secho(
            "Cline: the VS Code extension needs 'Enable Hooks' in feature settings "
            "and a project hook (scope setup --adapter cline --project <dir>).",
            fg=typer.colors.YELLOW,
        )


@app.command("status")
def status_cmd(
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Also print the full capability matrix (honest coverage labels).",
    ),
) -> None:
    """Show Scope protection status (ScopeBar-aligned)."""
    from scope.ui.render_status import render_status
    from scope.verification.status_json import status_payload
    from scope.watch.protection import status_protection_snapshot

    paths = _paths()
    snap = status_protection_snapshot(paths)
    if as_json:
        payload = status_payload(paths)
        typer.echo(json.dumps(payload, indent=2))
        if not payload.get("ok", True):
            raise typer.Exit(code=1)
        return

    rows = None
    if verbose:
        from scope.adapters.registry import list_adapters

        rows = [row for adapter in list_adapters() for row in adapter.status_rows(paths)]
    render_status(paths, rows_matrix=rows, verbose=verbose)
    # Hard-fail when an installed agent is inactive/failed (e.g. Codex untrusted)
    # or critical install-health checks fail (tamper, neutered launcher, bad rules).
    if snap.unhealthy:
        for agent in snap.agents:
            if agent.status not in {"inactive", "failed"}:
                continue
            if agent.adapter == "codex" or "INACTIVE" in (agent.detail or "").upper():
                typer.secho(
                    "Codex Scope hooks are inactive until trusted: "
                    "`scope setup --adapter codex --trust-codex-hooks` "
                    "(or in Codex: /hooks → Scope guard → trust). "
                    "Never use --dangerously-bypass-hook-trust.",
                    fg=typer.colors.RED,
                    err=True,
                )
                break
        if snap.install_unhealthy and snap.install_issues:
            issue = snap.install_issues[0]
            typer.secho(
                f"Install unhealthy ({issue.name}): {issue.detail}",
                fg=typer.colors.RED,
                err=True,
            )
        raise typer.Exit(code=1)


@app.command("profile")
def profile_cmd(
    name: ProfileName = typer.Argument(..., help="balanced | autonomous | strict"),
    adapter: str = typer.Option(
        "cursor",
        "--adapter",
        "-a",
        help="Agent adapter to re-apply (default: cursor).",
    ),
    project: Path | None = typer.Option(None, "--project"),
    wrap_shell: bool | None = typer.Option(
        None,
        "--wrap-shell/--no-wrap-shell",
        help="Enable/disable require-scope-run wrap mode (default: keep current).",
    ),
) -> None:
    """Switch autonomy profile (backs up, then merges)."""
    paths = _paths()
    info = get_profile(name)
    typer.echo(f"{info.name.value}: {info.summary}")
    try:
        targets = parse_adapter_ids(adapter)
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    try:
        for aid in targets:
            result = _apply_one_adapter(
                paths,
                aid,
                name,
                project=project,
                create_cursor_dir=True,
                create_config_dir=True,
                wrap_shell=wrap_shell,
                rebuild_runtime=False,
            )
            typer.echo(f"Applied {result.adapter.value}. Backup id: {result.backup_id}")
    except (RuntimeError, FileNotFoundError, ValueError) as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc


@app.command("profiles")
def profiles_cmd() -> None:
    """List built-in profiles."""
    for item in list_profiles():
        default = " (default)" if item.name == DEFAULT_PROFILE else ""
        typer.echo(f"{item.name.value}{default}: {item.summary}")


def _rollback_one(paths: ScopePaths, aid: AdapterId, *, force: bool) -> list[str]:
    from scope.adapters.claude_code.apply import rollback_claude
    from scope.adapters.codex.apply import rollback_codex
    from scope.adapters.cursor.apply import rollback_to_original

    if aid == AdapterId.CURSOR:
        restored = rollback_to_original(paths, force=force)
        typer.echo("Rolled back Cursor config.")
        return restored
    if aid == AdapterId.CLAUDE_CODE:
        restored = rollback_claude(paths, force=force).restored
        typer.echo("Rolled back Claude Code settings.json.")
        return restored
    if aid == AdapterId.CODEX:
        restored = rollback_codex(paths, force=force).restored
        typer.echo("Rolled back Codex config.")
        return restored
    from scope.adapters.registry import get_adapter

    restored = get_adapter(aid).rollback(paths, force=force).restored
    typer.echo(f"Rolled back {ADAPTER_DISPLAY_NAMES[aid]} hook config.")
    return restored


@app.command("rollback")
def rollback_cmd(
    adapter: str | None = typer.Option(
        None,
        "--adapter",
        "-a",
        help="Adapter to roll back: cursor | claude-code | codex | devin | cline | gemini | "
        "copilot | kiro. Omit to restore every installed adapter.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Discard post-setup edits that conflict with Scope's last apply.",
    ),
) -> None:
    """Restore agent config to the pre-Scope backup and clear that adapter's state."""
    from scope.adapters.claude_code.apply import ClaudeRollbackConflictError
    from scope.adapters.codex.apply import CodexRollbackConflictError
    from scope.adapters.cursor.apply import RollbackConflictError
    from scope.adapters.file_hook import FileHookRollbackConflictError

    paths = _paths()
    state = load_state(paths)
    if adapter:
        try:
            targets = parse_adapter_ids(adapter)
        except ValueError as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1) from exc
    else:
        # Plain `scope rollback` restores all installed adapters.
        keys = list(state.adapters.keys()) if state and state.adapters else []
        if not keys and state and state.adapter:
            keys = [state.adapter]
        if not keys:
            typer.secho("No Scope install state; nothing to roll back.", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1)
        targets = []
        for key in keys:
            try:
                targets.append(parse_adapter_id(key))
            except ValueError:
                continue
        if not targets:
            typer.secho("No Scope install state; nothing to roll back.", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1)

    restored_all: list[str] = []
    try:
        for aid in targets:
            restored_all.extend(_rollback_one(paths, aid, force=force))
    except FileNotFoundError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    except (
        RollbackConflictError,
        ClaudeRollbackConflictError,
        CodexRollbackConflictError,
        FileHookRollbackConflictError,
    ) as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    for path in restored_all:
        typer.echo(f"Restored: {path}")
    if not restored_all:
        typer.echo("No prior files in the backup (config was empty before setup).")


@app.command("uninstall")
def uninstall_cmd(
    adapter: str = typer.Option(
        "all",
        "--adapter",
        "-a",
        help="Adapter to uninstall: cursor | claude-code | codex | devin | cline | gemini | "
        "antigravity | copilot | kiro | all (default: all).",
    ),
    restore: bool = typer.Option(
        True,
        "--restore/--no-restore",
        help="Restore the pre-install backup (default: restore).",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="Non-interactive: proceed without confirmation prompts.",
    ),
    no_bar: bool = typer.Option(
        False,
        "--no-bar",
        help="Skip ScopeBar login-item unregister (also skipped when HOME is not the "
        "real account home).",
    ),
) -> None:
    """Remove hooks (restore backups), ask ScopeBar to drop its login item, print brew hints."""
    from scope.bar.client import brew_uninstall_hints, discover_app, is_macos, unregister_login_item
    from scope.config.install_stamp import load_stamp
    from scope.config.paths import is_real_user_home

    paths = _paths()
    try:
        targets = parse_adapter_ids(adapter)
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    if not yes and adapter.strip().lower() == "all":
        if not typer.confirm("Uninstall Scope from all agents and restore backups?", default=True):
            typer.echo("Cancelled.")
            raise typer.Exit(code=0)

    uninstalled_cursor = False
    for aid in targets:
        if aid == AdapterId.CURSOR:
            from scope.adapters.cursor.apply import uninstall_cursor

            restored = uninstall_cursor(paths, restore=restore)
            uninstalled_cursor = True
        elif aid == AdapterId.CLAUDE_CODE:
            from scope.adapters.claude_code.apply import uninstall_claude

            restored = uninstall_claude(paths, restore=restore)
        elif aid == AdapterId.CODEX:
            from scope.adapters.codex.apply import uninstall_codex

            restored = uninstall_codex(paths, restore=restore)
        else:
            from scope.adapters.registry import get_adapter

            restored = get_adapter(aid).uninstall(paths, restore=restore)
        typer.echo(f"Scope uninstall complete ({aid.value}).")
        for path in restored:
            typer.echo(f"Restored: {path}")
        if restore and not restored:
            typer.echo("No backup files to restore (or already clean).")

    if uninstalled_cursor:
        # D051: stubs keep running Cursor sessions from fail-closed; restart clears them.
        typer.echo("Restart Cursor to finish removing Scope.")

    # Login item — never delete a non-brew .app ourselves.
    # Fake HOME / --no-bar must not drive the host ScopeBar login item.
    stamp = load_stamp(paths)
    app = discover_app(paths) if is_macos() else None
    touch_bar = app is not None and not no_bar and is_real_user_home(paths.home)
    if touch_bar:
        result = unregister_login_item(app)
        if result.ok:
            typer.echo("Asked ScopeBar to unregister its login item.")
        else:
            typer.secho(
                f"Could not reach ScopeBar to unregister login: {result.detail}",
                fg=typer.colors.YELLOW,
                err=True,
            )
        typer.echo(
            "ScopeBar.app was not deleted "
            "(only brew uninstall --cask scope-bar removes a brew-managed app)."
        )
    elif app is not None and (no_bar or not is_real_user_home(paths.home)):
        typer.echo(
            "Skipped ScopeBar login-item unregister "
            "(--no-bar or HOME is not the real account home)."
        )

    from scope.hardening.leftover_guard import cleanup_leftovers_and_report

    for note in cleanup_leftovers_and_report(paths):
        typer.echo(f"  · {note}")

    method = stamp.method if stamp else "unknown"
    for line in brew_uninstall_hints(method=method):
        typer.echo(line)


@app.command("run")
def run_cmd(
    command: list[str] = typer.Argument(
        None, help="Command and args to run under OS sandbox."
    ),
    workspace: Path = typer.Option(
        Path.cwd(),
        "--workspace",
        "-w",
        help="Workspace root allowed for writes.",
    ),
    agent: str | None = typer.Option(
        None,
        "--agent",
        "-a",
        help="Attribute activity to adapter (cursor|claude-code|codex|devin|cline|gemini|copilot|kiro). "
        "With SCOPE_AGENT_LAUNCH=1 and no command, launch that agent's CLI.",
    ),
) -> None:
    """Run a command under Seatbelt (macOS) or Landlock (Linux). Fail closed if unavailable."""
    import os
    import shutil

    from scope.activity.recorder import ActivityRecorder
    from scope.config.profiles import DEFAULT_PROFILE
    from scope.core.models import EvidenceKind
    from scope.enforcement.hardlinks import decide_hardlink_preflight
    from scope.enforcement.wrap import effective_run_cwd, run_sandboxed

    paths = _paths()
    cmd = list(command or [])
    if agent:
        aid = parse_adapter_id(agent)
        os.environ["SCOPE_ADAPTER"] = aid.value
        if not cmd and os.environ.get("SCOPE_AGENT_LAUNCH", "").strip() in {
            "1",
            "true",
            "yes",
        }:
            # Experimental: resolve a known CLI when command omitted (D058).
            binary = {
                AdapterId.CURSOR: "cursor-agent",
                AdapterId.CLAUDE_CODE: "claude",
                AdapterId.CODEX: "codex",
                AdapterId.DEVIN: "devin",
                AdapterId.CLINE: "cline",
                AdapterId.GEMINI_CLI: "gemini",
                AdapterId.COPILOT: "copilot",
                AdapterId.KIRO: "kiro-cli",
            }[aid]
            resolved = shutil.which(binary)
            if not resolved:
                typer.secho(
                    f"SCOPE_AGENT_LAUNCH set but {binary!r} not on PATH.",
                    fg=typer.colors.RED,
                    err=True,
                )
                raise typer.Exit(code=1)
            cmd = [resolved]
        elif not cmd:
            typer.secho(
                "No command provided. Pass a command after --, or set "
                "SCOPE_AGENT_LAUNCH=1 to launch the agent CLI.",
                fg=typer.colors.RED,
                err=True,
            )
            raise typer.Exit(code=1)
    if not cmd:
        typer.secho("No command provided.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    state = load_state(paths)
    profile = state.profile if state else DEFAULT_PROFILE
    preflight = decide_hardlink_preflight(
        workspace=workspace, home=paths.home, profile=profile
    )
    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        "hardlink_preflight",
        evidence=EvidenceKind.OBSERVED,
        action=preflight.action,
        profile=preflight.profile.value,
        hits=len(preflight.result.hits),
        detail=preflight.result.detail,
    )
    if preflight.action == "refuse":
        typer.secho(
            "Hardlink preflight REFUSE (strict): workspace file(s) share an inode "
            "with a protected path. Remove the alias or switch profile.",
            fg=typer.colors.RED,
            err=True,
        )
        for msg in preflight.messages:
            typer.secho(f"  {msg}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    if preflight.action == "warn":
        typer.secho(
            "Hardlink preflight WARN: workspace file(s) may alias protected secrets.",
            fg=typer.colors.YELLOW,
            err=True,
        )
        for msg in preflight.messages:
            typer.secho(f"  {msg}", fg=typer.colors.YELLOW, err=True)

    from scope.core.workspace_sanity import refuse_unsafe_workspace

    try:
        refuse_unsafe_workspace(workspace, home=paths.home)
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc

    run_cwd = effective_run_cwd(workspace)
    try:
        proc = run_sandboxed(cmd, workspace=workspace, home=paths.home, cwd=run_cwd)
    except Exception as exc:  # noqa: BLE001
        typer.secho(f"OS sandbox unavailable (fail closed): {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    from scope.activity.denials import classify_os_run_denial

    denial = classify_os_run_denial(
        argv=cmd,
        returncode=proc.returncode,
        stderr=proc.stderr or "",
        stdout=proc.stdout or "",
    )
    emit_kwargs: dict = {
        "argv": cmd,
        "returncode": proc.returncode,
        "workspace": str(workspace),
        "cwd": str(run_cwd),
    }
    if denial:
        emit_kwargs.update(
            {
                "blocked": True,
                "permission": "deny",
                "rule_id": denial.rule_id,
                "reason": denial.reason,
            }
        )
        evidence = (
            EvidenceKind.OBSERVED if denial.evidence == "observed" else EvidenceKind.INFERRED
        )
    else:
        evidence = EvidenceKind.OBSERVED
        if proc.returncode == 0:
            emit_kwargs["permission"] = "allow"

    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        "os_run",
        evidence=evidence,
        **emit_kwargs,
    )
    if proc.stdout:
        typer.echo(proc.stdout, nl=not proc.stdout.endswith("\n"))
    if proc.stderr:
        typer.echo(proc.stderr, nl=not proc.stderr.endswith("\n"), err=True)
    raise typer.Exit(code=proc.returncode)


@app.command("verify")
def verify_cmd(
    scenario: str | None = typer.Option(
        None,
        "--scenario",
        "-s",
        help="Named scenario (builtin or ~/.scope/scenarios/). Default suite if omitted with --all.",
    ),
    all_scenarios: bool = typer.Option(
        False,
        "--all",
        help="Run every known scenario (builtin + user).",
    ),
    list_only: bool = typer.Option(
        False,
        "--list",
        help="List available scenarios and exit.",
    ),
) -> None:
    """Run safe OS boundary scenarios in a temp fixture (never real credentials)."""
    from scope.activity.recorder import ActivityRecorder
    from scope.core.models import EvidenceKind
    from scope.enforcement.probes import save_probe_results
    from scope.verification.scenarios import (
        list_scenario_specs,
        results_to_probe_list,
        run_scenario,
        save_last_scenario_run,
    )

    paths = _paths()
    paths.ensure()
    specs = list_scenario_specs(user_dir=paths.scenarios_dir)
    if list_only:
        for spec in specs:
            typer.echo(f"{spec.name}\t{spec.source}\t{spec.description}")
        return

    if all_scenarios:
        selected = specs
    elif scenario:
        selected = [s for s in specs if s.name == scenario]
        if not selected:
            typer.secho(f"Unknown scenario: {scenario}", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1)
    else:
        selected = [s for s in specs if s.name == "default"] or specs[:1]

    results = []
    all_ok = True
    for spec in selected:
        result = run_scenario(spec)
        results.append(result)
        flag = "PASS" if result.ok else "FAIL"
        typer.echo(f"scenario:{result.name}:{flag}:{result.detail}")
        for item in result.outcomes:
            oflag = "PASS" if item.ok else "FAIL"
            typer.echo(f"{item.name}:{oflag}:{item.backend}:{item.detail}")
            ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
                "os_verify",
                evidence=EvidenceKind.OBSERVED,
                scenario=result.name,
                name=item.name,
                ok=item.ok,
                backend=item.backend,
                detail=item.detail,
            )
        all_ok = all_ok and result.ok

    outcomes = results_to_probe_list(results)
    save_probe_results(paths, outcomes)
    save_last_scenario_run(paths.scope_home / "last_scenarios.json", results)
    if not all_ok:
        raise typer.Exit(code=1)
    typer.echo("OS boundary scenarios: all PASS")
    typer.echo(f"Probe cache: {paths.scope_home / 'last_verify.json'}")


@app.command("activity")
def activity_cmd(
    since: str | None = typer.Option(None, "--since", help="ISO timestamp lower bound."),
    blocked: bool = typer.Option(False, "--blocked", help="Only denied/failed/refuse events."),
    profile: str | None = typer.Option(None, "--profile", help="Filter by profile field."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON array of events."),
    limit: int = typer.Option(200, "--limit", help="Max events (from end of match set)."),
    min_severity: str | None = typer.Option(
        None,
        "--min-severity",
        help="Only events at this severity or higher: harmless|medium|high|severe.",
    ),
) -> None:
    """Show activity history from redacted JSONL (skips corrupt lines)."""
    from scope.activity.query import ActivitySinceError, query_activity
    from scope.activity.severity import parse_severity

    paths = _paths()
    if min_severity is not None and parse_severity(min_severity) is None:
        typer.secho(
            "Invalid --min-severity; use harmless|medium|high|severe",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)
    log_path = paths.logs_dir / "activity.jsonl"
    try:
        result = query_activity(
            log_path,
            since=since,
            blocked_only=blocked,
            profile=profile,
            limit=limit,
            min_severity=min_severity,
            severity_config_path=paths.scope_home / "severity.toml",
        )
    except ActivitySinceError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    if as_json:
        typer.echo(
            json.dumps(
                {
                    "events": result.events,
                    "lines_ok": result.lines_ok,
                    "lines_bad": result.lines_bad,
                    "truncated": result.truncated,
                },
                indent=2,
            )
        )
    else:
        from scope.ui.render_activity import render_activity

        render_activity(paths, result)
    if result.lines_bad:
        typer.secho(
            f"Skipped {result.lines_bad} corrupt JSONL line(s).",
            fg=typer.colors.YELLOW,
            err=True,
        )


@app.command("log")
def log_cmd(
    since: str | None = typer.Option(None, "--since"),
    blocked: bool = typer.Option(False, "--blocked"),
    profile: str | None = typer.Option(None, "--profile"),
    as_json: bool = typer.Option(False, "--json"),
    limit: int = typer.Option(200, "--limit"),
    min_severity: str | None = typer.Option(None, "--min-severity"),
) -> None:
    """Alias for `scope activity`."""
    activity_cmd(
        since=since,
        blocked=blocked,
        profile=profile,
        as_json=as_json,
        limit=limit,
        min_severity=min_severity,
    )


@app.command("watch")
def watch_cmd(
    log_path: Path | None = typer.Option(
        None,
        "--log",
        help="Activity JSONL path (default: ~/.scope/logs/activity.jsonl).",
    ),
) -> None:
    """Live Textual TUI for activity (read-only). Requires scope-guard[watch]."""
    try:
        import textual  # noqa: F401
    except ImportError as exc:
        typer.secho(
            "scope watch needs Textual. Install with:\n"
            "  pip install 'scope-guard[watch]'\n"
            "  # or:  uv pip install 'scope-guard[watch]'",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1) from exc

    from scope.watch.app import run_watch

    paths = _paths()
    paths.ensure()
    run_watch(paths, log_path=log_path)


@app.command("doctor")
def doctor_cmd(
    workspace: Path = typer.Option(Path.cwd(), "--workspace", "-w"),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Also print raw check ids (legacy table).",
    ),
) -> None:
    """Inspect Scope install integrity with honest coverage labels."""
    from scope.core.labels import CoverageLabel
    from scope.ui.render_doctor import render_doctor
    from scope.verification.doctor import run_doctor
    from scope.verification.status_json import doctor_payload

    paths = _paths()
    from scope.adapters.cursor.runtime import runtime_cli_version_mismatch

    mismatch = runtime_cli_version_mismatch(paths)
    if mismatch and not as_json:
        typer.secho(mismatch, fg=typer.colors.RED, err=True)

    if as_json:
        payload = doctor_payload(paths, workspace=workspace)
        typer.echo(json.dumps(payload, indent=2))
        if not payload.get("ok"):
            raise typer.Exit(code=1)
        return

    checks = run_doctor(paths, workspace=workspace)
    render_doctor(paths, checks, verbose=verbose)
    if mismatch:
        typer.secho(mismatch, fg=typer.colors.RED, err=True)
    # Exit non-zero only on FAILED checks (not advisory/unverified).
    if any(c.label == CoverageLabel.FAILED for c in checks):
        raise typer.Exit(code=1)


@app.command("repair")
def repair_cmd(
    rebuild_runtime: bool = typer.Option(
        False,
        "--rebuild-runtime",
        help="Force rebuild of the hook Python runtime before restoring launchers.",
    ),
) -> None:
    """Restore tampered hooks and re-lock ~/.scope permissions."""
    from scope.hardening.integrity import check_integrity, repair_integrity
    from scope.hardening.permissions import harden_scope_tree

    paths = _paths()
    if load_state(paths) is None:
        typer.secho(
            "Scope is not installed. Fix: scope init",
            fg=typer.colors.YELLOW,
            err=True,
        )
        raise typer.Exit(code=1)

    before = check_integrity(paths)
    if before.ok and not before.missing_record:
        typer.echo("Hooks look intact — refreshing permissions and integrity record.")
    else:
        typer.echo(f"Repairing: {before.detail}")

    notes = repair_integrity(paths, rebuild_runtime=rebuild_runtime)
    harden_scope_tree(paths)
    for note in notes:
        typer.echo(f"  · {note}")

    after = check_integrity(paths)
    if after.ok:
        typer.secho("Repair complete. Restart your agent so hooks reload.", fg=typer.colors.GREEN)
    else:
        typer.secho(
            f"Repair finished but integrity still reports: {after.detail}",
            fg=typer.colors.YELLOW,
            err=True,
        )
        raise typer.Exit(code=1)


@app.command("update")
def update_cmd(
    check: bool = typer.Option(
        False,
        "--check",
        help="Show installed vs available version; change nothing.",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="Non-interactive: skip the confirmation prompt.",
    ),
) -> None:
    """Upgrade Scope (Homebrew auto; others print the exact command) and refresh hooks."""
    from scope.ui.render_update import render_update
    from scope.update.flow import run_update

    paths = _paths()

    def _confirm(prompt: str) -> bool:
        return bool(typer.confirm(prompt, default=True))

    try:
        result = run_update(
            paths,
            check_only=check,
            assume_yes=yes,
            confirm=None if yes or check else _confirm,
        )
    except Exception as exc:  # noqa: BLE001 — surface as readable CLI error, never traceback
        from scope.ui.render_error import print_cli_error

        print_cli_error(str(exc), why="Scope could not finish the update.", fix="scope update --help")
        raise typer.Exit(code=1) from None

    render_update(result)
    if not result.ok:
        raise typer.Exit(code=1)


@app.command("report")
def report_cmd() -> None:
    """Write Markdown + JSON report of last verify and activity summary."""
    from scope.verification.report import write_report

    paths = _paths()
    md_path, json_path = write_report(paths)
    typer.echo(f"Wrote {md_path}")
    typer.echo(f"Wrote {json_path}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
