"""CLI: scope protect / unprotect / rules / rules check (D071)."""

from __future__ import annotations

from pathlib import Path

import typer

from scope.config.paths import scope_paths

rules_app = typer.Typer(
    name="rules",
    help="List and check custom protect rules.",
    no_args_is_help=False,
    add_completion=False,
)


def _workspace_opt(workspace: Path | None) -> Path:
    return (workspace or Path.cwd()).expanduser().resolve()


def register(app: typer.Typer) -> None:
    """Attach protect / unprotect / rules commands to the root Typer app."""

    @app.command("protect")
    def protect_cmd(
        path: str = typer.Argument(..., help="Path or glob to protect (e.g. ~/Clients/**)."),
        warn: bool = typer.Option(
            False, "--warn", help="Allow but log + notify at medium severity."
        ),
        block: bool = typer.Option(
            False, "--block", help="Deny in hooks (default)."
        ),
        name: str | None = typer.Option(
            None, "--name", "-n", help="Human-readable rule name."
        ),
        repo: bool = typer.Option(
            False,
            "--repo",
            help="Write to .scope.toml in the workspace (team-shared) instead of ~/.scope/rules.toml.",
        ),
        workspace: Path | None = typer.Option(
            None,
            "--workspace",
            "-w",
            help="Workspace root for --repo (default: cwd).",
        ),
    ) -> None:
        """Add a custom protect rule (block by default)."""
        from scope.config.rules import RulesError, add_protect_rule

        if warn and block:
            typer.secho("Use only one of --warn or --block.", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1)
        action = "warn" if warn else "block"
        paths = scope_paths()
        paths.ensure()
        ws = _workspace_opt(workspace) if repo else (_workspace_opt(workspace) if workspace else Path.cwd())
        try:
            rule = add_protect_rule(
                home=paths.home,
                workspace=ws if repo else None,
                path_pattern=path,
                name=name,
                action=action,  # type: ignore[arg-type]
                repo=repo,
            )
        except RulesError as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1) from exc
        where = "repo .scope.toml" if repo else "~/.scope/rules.toml"
        typer.secho(
            f"Protected {path!r} as {rule.name!r} ({action}) in {where}.",
            fg=typer.colors.GREEN,
        )

    @app.command("unprotect")
    def unprotect_cmd(
        selector: str = typer.Argument(..., help="Rule name or path pattern to remove."),
        repo_only: bool = typer.Option(
            False, "--repo", help="Only edit workspace .scope.toml."
        ),
        global_only: bool = typer.Option(
            False, "--global", help="Only edit ~/.scope/rules.toml."
        ),
        workspace: Path | None = typer.Option(
            None,
            "--workspace",
            "-w",
            help="Workspace root when editing repo rules (default: cwd).",
        ),
    ) -> None:
        """Remove a custom protect rule by name or path."""
        from scope.config.rules import RulesError, remove_protect_rule

        if repo_only and global_only:
            typer.secho("Use only one of --repo or --global.", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1)
        repo_flag: bool | None
        if repo_only:
            repo_flag = True
        elif global_only:
            repo_flag = False
        else:
            repo_flag = None
        paths = scope_paths()
        ws = _workspace_opt(workspace)
        try:
            messages = remove_protect_rule(
                home=paths.home,
                workspace=ws,
                selector=selector,
                repo=repo_flag,
            )
        except RulesError as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1) from exc
        for msg in messages:
            typer.echo(msg)

    @rules_app.callback(invoke_without_command=True)
    def rules_root(
        ctx: typer.Context,
        workspace: Path | None = typer.Option(
            None,
            "--workspace",
            "-w",
            help="Workspace for repo .scope.toml merge (default: cwd).",
        ),
    ) -> None:
        """List effective protect rules (built-in + global + repo)."""
        if ctx.invoked_subcommand is not None:
            return
        _print_rules_table(_workspace_opt(workspace))

    @rules_app.command("check")
    def rules_check_cmd(
        path: str = typer.Argument(..., help="Path to test against effective rules."),
        workspace: Path | None = typer.Option(
            None,
            "--workspace",
            "-w",
            help="Workspace for repo rules (default: cwd).",
        ),
        op: str = typer.Option(
            "read",
            "--op",
            help="Operation to check: read | write | shell (default: read).",
        ),
    ) -> None:
        """Show which protect rule matches a path (and the action)."""
        from scope.config.rules import load_effective_rules, match_path
        from scope.ui.console import get_console

        op_norm = op.strip().lower()
        if op_norm not in {"read", "write", "shell"}:
            typer.secho("op must be read, write, or shell", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1)
        paths = scope_paths()
        ws = _workspace_opt(workspace)
        loaded = load_effective_rules(home=paths.home, workspace=ws)
        for err in loaded.errors():
            typer.secho(err, fg=typer.colors.RED, err=True)
        target = Path(path).expanduser()
        hit = match_path(target, loaded.rules, home=paths.home, op=op_norm)  # type: ignore[arg-type]
        console = get_console()
        if hit is None:
            # Still mention built-in via policy for honesty
            from scope.config.profiles import get_profile
            from scope.core.models import Action, ActionKind
            from scope.core.policy import decide

            kind = {
                "read": ActionKind.READ_FILE,
                "write": ActionKind.WRITE_FILE,
                "shell": ActionKind.SHELL,
            }[op_norm]
            decision = decide(
                Action(
                    kind=kind,
                    path=str(target) if op_norm != "shell" else None,
                    command=f"cat {target}" if op_norm == "shell" else None,
                    workspace=ws,
                    home=paths.home,
                ),
                get_profile("balanced"),
            )
            if decision.rule_id in {
                "fs.protected",
                "fs.env_outside_workspace",
                "shell.sensitive_path",
                "shell.sensitive_marker",
                "shell.secret_read",
            }:
                console.print(
                    f"[bold]{path}[/bold] → built-in "
                    f"[red]block[/red] ({decision.rule_id})"
                )
            else:
                console.print(f"[bold]{path}[/bold] → no protect rule matches ({op_norm})")
            return
        color = "red" if hit.rule.action == "block" else "yellow"
        console.print(
            f"[bold]{path}[/bold] → [{color}]{hit.rule.action}[/{color}] "
            f"rule [cyan]{hit.rule.name}[/cyan] "
            f"(source={hit.rule.source}, pattern={hit.matched_pattern!r}, "
            f"id={hit.rule.rule_id})"
        )

    app.add_typer(rules_app, name="rules")


def _print_rules_table(workspace: Path) -> None:
    from rich.table import Table

    from scope.config.rules import builtin_rule_entries, load_effective_rules
    from scope.ui.console import get_console

    paths = scope_paths()
    loaded = load_effective_rules(home=paths.home, workspace=workspace)
    console = get_console(stderr=True)
    for err in loaded.errors():
        console.print(f"[red]{err}[/red]")

    table = Table(title="Scope protect rules", show_lines=False, expand=True)
    table.add_column("Source", style="dim", no_wrap=True)
    table.add_column("Name")
    table.add_column("Action", no_wrap=True)
    table.add_column("Ops", no_wrap=True)
    table.add_column("Paths")

    for rule in builtin_rule_entries(home=paths.home):
        table.add_row(
            "built-in",
            rule.name,
            "block",
            ",".join(rule.ops),
            f"{len(rule.paths)} paths (credentials, agent config, …)",
        )
    for rule in loaded.rules:
        table.add_row(
            rule.source,
            rule.name,
            rule.action,
            ",".join(rule.ops),
            ", ".join(rule.raw_paths),
        )
    get_console().print(table)
    if not loaded.rules:
        get_console().print(
            "[dim]No custom rules yet. Try: scope protect '~/Documents/Taxes' --name Taxes[/dim]"
        )
