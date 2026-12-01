"""Typer CLI — setup | status | profile | rollback | uninstall | run | verify | activity | doctor | report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from scope import __version__
from scope.adapters.cursor.apply import apply_profile, rollback_to_original, uninstall_cursor
from scope.adapters.cursor.detect import detect_cursor
from scope.adapters.cursor.status import cursor_status_rows, format_status_table
from scope.config.paths import scope_paths
from scope.config.profiles import DEFAULT_PROFILE, ProfileName, get_profile, list_profiles
from scope.config.state import load_state

app = typer.Typer(
    name="scope",
    help="Scope — autonomy, within boundaries. Local AI coding-agent security companion.",
    no_args_is_help=True,
    add_completion=False,
)


def _paths():
    return scope_paths()


@app.callback()
def _root() -> None:
    """Scope CLI root."""


@app.command("version")
def version_cmd() -> None:
    """Print Scope version."""
    typer.echo(__version__)


@app.command("setup")
def setup_cmd(
    profile: ProfileName = typer.Option(
        DEFAULT_PROFILE,
        "--profile",
        "-p",
        help="Autonomy profile to apply (default: balanced).",
    ),
    project: Optional[Path] = typer.Option(
        None,
        "--project",
        help="Optional project directory (detects .cursor/).",
    ),
    create_cursor_dir: bool = typer.Option(
        True,
        "--create-cursor-dir/--no-create-cursor-dir",
        help="Create ~/.cursor if missing (tests/fixtures).",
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
) -> None:
    """Detect Cursor, back up config, apply a profile (default Balanced)."""
    paths = _paths()
    paths.ensure()
    layout = detect_cursor(paths, project_dir=project)
    if not layout.present and not create_cursor_dir:
        typer.secho(
            f"Cursor not detected at {paths.cursor_user_dir}. Open Cursor once, then retry.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    try:
        result = apply_profile(
            paths,
            profile,
            project_dir=project,
            create_cursor_dir=create_cursor_dir,
            wrap_shell=wrap_shell,
            rebuild_runtime=rebuild_runtime,
        )
    except RuntimeError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Applied profile: {result.profile.value}")
    typer.echo(f"Backup id:       {result.backup_id}")
    typer.echo(f"Wrap shell:      {wrap_shell}")
    typer.echo(f"Rebuild runtime: {rebuild_runtime}")
    for path in result.wrote:
        typer.echo(f"Wrote:           {path}")
    if result.created_cursor_dir:
        typer.echo(f"Created:         {paths.cursor_user_dir}")
    typer.echo("Next: scope status && scope verify && scope doctor")
    typer.secho(
        "Note: hooks call the policy engine (fail-closed). "
        "OS FS enforcement is via `scope run` / `scope verify` (Seatbelt/Landlock).",
        fg=typer.colors.YELLOW,
    )


@app.command("status")
def status_cmd() -> None:
    """Show honest agent / hook / OS coverage labels."""
    from scope.config.profiles import DEFAULT_PROFILE
    from scope.enforcement.hardlinks import decide_hardlink_preflight

    paths = _paths()
    state = load_state(paths)
    layout = detect_cursor(paths)
    typer.echo(f"Scope {__version__}")
    typer.echo(f"HOME={paths.home}")
    typer.echo(f"SCOPE_HOME={paths.scope_home}")
    typer.echo(f"Cursor user dir: {layout.user_dir} ({'present' if layout.present else 'missing'})")
    if state:
        typer.echo(
            f"Installed profile: {state.profile.value} (backup {state.backup_id}; "
            f"wrap_shell={state.wrap_shell_via_scope_run})"
        )
    else:
        typer.echo("Installed profile: (none)")
    typer.echo("")
    typer.echo(format_status_table(cursor_status_rows(paths)))
    typer.echo("")
    typer.echo("Labels: enforced-verified | configured-unverified | advisory | unsupported | failed")
    profile = state.profile if state else DEFAULT_PROFILE
    live = decide_hardlink_preflight(
        workspace=Path.cwd(), home=paths.home, profile=profile
    )
    if live.result.hits:
        color = typer.colors.RED if live.action == "refuse" else typer.colors.YELLOW
        typer.secho(
            f"Hardlink preflight ({live.action}) on cwd: {live.result.detail}",
            fg=color,
        )
        for msg in live.messages[:5]:
            typer.secho(f"  {msg}", fg=color)


@app.command("profile")
def profile_cmd(
    name: ProfileName = typer.Argument(..., help="balanced | autonomous | strict"),
    project: Optional[Path] = typer.Option(None, "--project"),
    wrap_shell: Optional[bool] = typer.Option(
        None,
        "--wrap-shell/--no-wrap-shell",
        help="Enable/disable require-scope-run wrap mode (default: keep current).",
    ),
) -> None:
    """Switch autonomy profile (backs up, then merges)."""
    paths = _paths()
    info = get_profile(name)
    typer.echo(f"{info.name.value}: {info.summary}")
    result = apply_profile(
        paths, name, project_dir=project, create_cursor_dir=True, wrap_shell=wrap_shell
    )
    typer.echo(f"Applied. Backup id: {result.backup_id}")


@app.command("profiles")
def profiles_cmd() -> None:
    """List built-in profiles."""
    for item in list_profiles():
        default = " (default)" if item.name == DEFAULT_PROFILE else ""
        typer.echo(f"{item.name.value}{default}: {item.summary}")


@app.command("rollback")
def rollback_cmd(
    force: bool = typer.Option(
        False,
        "--force",
        help="Discard post-setup Cursor edits that conflict with Scope's last apply.",
    ),
) -> None:
    """Restore Cursor config to the pre-Scope backup and clear install state."""
    from scope.adapters.cursor.apply import RollbackConflictError

    paths = _paths()
    try:
        restored = rollback_to_original(paths, force=force)
    except FileNotFoundError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    except RollbackConflictError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.echo("Rolled back to pre-Scope Cursor config.")
    for path in restored:
        typer.echo(f"Restored: {path}")
    if not restored:
        typer.echo("No prior Cursor files in the backup (config was empty before setup).")


@app.command("uninstall")
def uninstall_cmd(
    restore: bool = typer.Option(
        True,
        "--restore/--no-restore",
        help="Restore the pre-install backup (default: restore).",
    ),
) -> None:
    """Remove Scope install state and optionally restore Cursor config."""
    paths = _paths()
    restored = uninstall_cursor(paths, restore=restore)
    typer.echo("Scope uninstall complete.")
    for path in restored:
        typer.echo(f"Restored: {path}")
    if restore and not restored:
        typer.echo("No backup files to restore (or already clean).")


@app.command("run")
def run_cmd(
    command: list[str] = typer.Argument(..., help="Command and args to run under OS sandbox."),
    workspace: Path = typer.Option(
        Path.cwd(),
        "--workspace",
        "-w",
        help="Workspace root allowed for writes.",
    ),
) -> None:
    """Run a command under Seatbelt (macOS) or Landlock (Linux). Fail closed if unavailable."""
    from scope.activity.recorder import ActivityRecorder
    from scope.config.profiles import DEFAULT_PROFILE
    from scope.core.models import EvidenceKind
    from scope.enforcement.hardlinks import decide_hardlink_preflight
    from scope.enforcement.wrap import effective_run_cwd, run_sandboxed

    paths = _paths()
    if not command:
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
        proc = run_sandboxed(
            list(command), workspace=workspace, home=paths.home, cwd=run_cwd
        )
    except Exception as exc:  # noqa: BLE001
        typer.secho(f"OS sandbox unavailable (fail closed): {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    from scope.activity.denials import classify_os_run_denial

    denial = classify_os_run_denial(
        argv=list(command),
        returncode=proc.returncode,
        stderr=proc.stderr or "",
        stdout=proc.stdout or "",
    )
    emit_kwargs: dict = {
        "argv": list(command),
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
    scenario: Optional[str] = typer.Option(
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
    since: Optional[str] = typer.Option(None, "--since", help="ISO timestamp lower bound."),
    blocked: bool = typer.Option(False, "--blocked", help="Only denied/failed/refuse events."),
    profile: Optional[str] = typer.Option(None, "--profile", help="Filter by profile field."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON array of events."),
    limit: int = typer.Option(200, "--limit", help="Max events (from end of match set)."),
) -> None:
    """Show activity history from redacted JSONL (skips corrupt lines)."""
    from scope.activity.query import format_activity_text, query_activity

    paths = _paths()
    log_path = paths.logs_dir / "activity.jsonl"
    result = query_activity(
        log_path,
        since=since,
        blocked_only=blocked,
        profile=profile,
        limit=limit,
    )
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
        typer.echo(format_activity_text(result))
    if result.lines_bad:
        typer.secho(
            f"Skipped {result.lines_bad} corrupt JSONL line(s).",
            fg=typer.colors.YELLOW,
            err=True,
        )


@app.command("log")
def log_cmd(
    since: Optional[str] = typer.Option(None, "--since"),
    blocked: bool = typer.Option(False, "--blocked"),
    profile: Optional[str] = typer.Option(None, "--profile"),
    as_json: bool = typer.Option(False, "--json"),
    limit: int = typer.Option(200, "--limit"),
) -> None:
    """Alias for `scope activity`."""
    activity_cmd(since=since, blocked=blocked, profile=profile, as_json=as_json, limit=limit)


@app.command("doctor")
def doctor_cmd(
    workspace: Path = typer.Option(Path.cwd(), "--workspace", "-w"),
) -> None:
    """Inspect Scope install integrity with honest coverage labels."""
    from scope.core.labels import CoverageLabel
    from scope.verification.doctor import format_doctor, run_doctor

    paths = _paths()
    checks = run_doctor(paths, workspace=workspace)
    typer.echo(format_doctor(checks))
    # Exit non-zero only on FAILED checks (not advisory/unverified).
    if any(c.label == CoverageLabel.FAILED for c in checks):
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
