"""Typer CLI — setup | status | profile | rollback | uninstall | run | verify."""

from __future__ import annotations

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

    result = apply_profile(
        paths,
        profile,
        project_dir=project,
        create_cursor_dir=create_cursor_dir,
    )
    typer.echo(f"Applied profile: {result.profile.value}")
    typer.echo(f"Backup id:       {result.backup_id}")
    for path in result.wrote:
        typer.echo(f"Wrote:           {path}")
    if result.created_cursor_dir:
        typer.echo(f"Created:         {paths.cursor_user_dir}")
    typer.echo("Next: scope status && scope verify")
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
        typer.echo(f"Installed profile: {state.profile.value} (backup {state.backup_id})")
    else:
        typer.echo("Installed profile: (none)")
    typer.echo("")
    typer.echo(format_status_table(cursor_status_rows(paths)))
    typer.echo("")
    typer.echo("Labels: enforced-verified | configured-unverified | advisory | unsupported | failed")
    # Live cheap hardlink scan of cwd (D016) — warn/refuse policy depends on profile.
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
) -> None:
    """Switch autonomy profile (backs up, then merges)."""
    paths = _paths()
    info = get_profile(name)
    typer.echo(f"{info.name.value}: {info.summary}")
    result = apply_profile(paths, name, project_dir=project, create_cursor_dir=True)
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
    from scope.enforcement.wrap import run_sandboxed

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

    try:
        proc = run_sandboxed(list(command), workspace=workspace, home=paths.home)
    except Exception as exc:  # noqa: BLE001
        typer.secho(f"OS sandbox unavailable (fail closed): {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
        "os_run",
        evidence=EvidenceKind.OBSERVED,
        argv=list(command),
        returncode=proc.returncode,
        workspace=str(workspace),
    )
    if proc.stdout:
        typer.echo(proc.stdout, nl=not proc.stdout.endswith("\n"))
    if proc.stderr:
        typer.echo(proc.stderr, nl=not proc.stderr.endswith("\n"), err=True)
    raise typer.Exit(code=proc.returncode)


@app.command("verify")
def verify_cmd() -> None:
    """Run safe OS boundary probes in a temp fixture (never real credentials)."""
    from scope.activity.recorder import ActivityRecorder
    from scope.core.models import EvidenceKind
    from scope.enforcement.probes import save_probe_results
    from scope.enforcement.wrap import verify_os_boundaries

    paths = _paths()
    outcomes = verify_os_boundaries(home=None, workspace=None)
    save_probe_results(paths, outcomes)
    all_ok = True
    for item in outcomes:
        flag = "PASS" if item.ok else "FAIL"
        typer.echo(f"{item.name}:{flag}:{item.backend}:{item.detail}")
        # Skipped probes are recorded ok=True with detail starting with skipped:
        all_ok = all_ok and item.ok
        ActivityRecorder(paths.logs_dir / "activity.jsonl").emit(
            "os_verify",
            evidence=EvidenceKind.OBSERVED,
            name=item.name,
            ok=item.ok,
            backend=item.backend,
            detail=item.detail,
        )
    if not all_ok:
        raise typer.Exit(code=1)
    typer.echo("OS boundary probes: all PASS")
    typer.echo(f"Probe cache: {paths.scope_home / 'last_verify.json'}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
