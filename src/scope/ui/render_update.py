"""Rich output for ``scope update``."""

from __future__ import annotations

from rich.console import Console
from rich.style import Style
from rich.text import Text

from scope.core.labels import CoverageLabel
from scope.ui.console import console_width, get_console, use_color
from scope.ui.render_error import print_cli_error
from scope.ui.theme import FG, FG2, FG3, OK, WARN
from scope.ui.widgets import cmd_chip, print_section
from scope.update.flow import UpdateResult


def render_update(result: UpdateResult, *, console: Console | None = None) -> None:
    colored = use_color() if console is None else bool(console.color_system)
    con = console or get_console()
    w = console_width(con)

    if not result.ok:
        cmd = " ".join(result.failed_command) if result.failed_command else "scope update"
        print_cli_error(
            result.message,
            why="Scope could not finish the update.",
            fix=cmd if result.failed_command else "scope update --help",
            console=get_console(stderr=True),
        )
        return

    print_section(con, "Update", w)
    line = Text()
    line.append("Install  ", style=Style(color=FG3))
    line.append(
        result.origin.method,
        style=Style(bold=True, color=FG) if colored else Style(bold=True),
    )
    line.append(f" · {result.origin.installed_version}", style=Style(color=FG2))
    con.print(line)

    if result.available_version and result.origin.method == "brew":
        avail = Text()
        avail.append("Brew     ", style=Style(color=FG3))
        show = result.available_version
        if result.check_only or (result.brew_report and not result.brew_report.already_latest):
            show = f"{result.origin.installed_version} → {result.available_version}"
        avail.append(show, style=Style(color=FG))
        con.print(avail)

    con.print()
    status = Text()
    if result.message.startswith("Cancelled"):
        status.append("○ ", style=Style(color=WARN) if colored else None)
    else:
        status.append("✓ ", style=Style(bold=True, color=OK) if colored else Style(bold=True))
    lines = result.message.splitlines() or [""]
    status.append(lines[0], style=Style(color=FG))
    con.print(status)
    for chunk in lines[1:]:
        con.print(Text(chunk, style=Style(color=FG)))

    if (
        result.origin.hint
        and result.origin.method != "brew"
        and not result.message.startswith("Cancelled")
    ):
        con.print()
        print_section(con, "Upgrade command", w)
        hint = Text("  ", style=Style(color=FG2))
        hint.append(
            result.origin.hint,
            style=Style(bold=True, color=FG) if colored else Style(bold=True),
        )
        con.print(hint)

    if result.brew_report and result.brew_report.notes and not result.check_only:
        con.print()
        print_section(con, "Brew", w)
        for note in result.brew_report.notes:
            row = Text()
            row.append("· ", style=Style(color=FG3))
            row.append(note, style=Style(color=FG2))
            con.print(row)

    if result.hook_notes and not result.check_only:
        con.print()
        print_section(con, "Hooks", w)
        for note in result.hook_notes[:8]:
            row = Text()
            row.append("· ", style=Style(color=FG3))
            row.append(note, style=Style(color=FG2))
            con.print(row)

    if result.doctor_checks and not result.check_only:
        con.print()
        print_section(con, "Doctor", w)
        failed = [c for c in result.doctor_checks if c.label == CoverageLabel.FAILED]
        summary = Text()
        summary.append(f"{len(result.doctor_checks)} checks", style=Style(color=FG))
        if failed:
            summary.append(f" · {len(failed)} failed", style=Style(color=WARN) if colored else None)
        else:
            summary.append(" · healthy", style=Style(color=OK) if colored else None)
        con.print(summary)
        for check in failed[:3]:
            row = Text()
            row.append("✗ ", style=Style(color=WARN) if colored else None)
            row.append(f"{check.name}: {check.detail}", style=Style(color=FG2))
            con.print(row)
        if not failed:
            tip = Text()
            tip.append("Next: ", style=Style(color=FG3))
            tip.append_text(cmd_chip("scope doctor") if colored else Text("scope doctor"))
            con.print(tip)
