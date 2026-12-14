"""Pretty screens for the ``scope init`` install wizard."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.style import Style
from rich.table import Table
from rich.text import Text

from scope.adapters.base import ADAPTER_DISPLAY_NAMES, ADAPTER_NAME_COL, AdapterId, ApplyResult
from scope.ui.console import console_width, get_console, use_color
from scope.ui.theme import FG, FG2, FG3, HAIR, OK, WARN
from scope.ui.widgets import cmd_chip, print_section

if TYPE_CHECKING:
    from scope.cli.wizard import EnvCheck, WizardPlan


def render_wizard_welcome(
    env_checks: list[EnvCheck],
    *,
    console: Console | None = None,
    width: int | None = None,
) -> None:
    colored = use_color() if console is None else bool(console.color_system)
    con = console or get_console(width=width)
    w = width or console_width(con)

    title = Text()
    title.append("SCOPE", style=Style(bold=True, color=FG) if colored else Style(bold=True))
    title.append("  install wizard", style=Style(color=FG2))

    body_lines: list[Text] = [
        Text("Autonomy, within boundaries.", style=Style(color=FG2)),
        Text(""),
        Text("This wizard will:", style=Style(color=FG)),
        Text("  · detect AI coding agents", style=Style(color=FG2)),
        Text("  · choose a policy preset", style=Style(color=FG2)),
        Text("  · optionally trust Codex hooks (with consent)", style=Style(color=FG2)),
        Text("  · optionally start ScopeBar at login", style=Style(color=FG2)),
        Text("  · show a review before writing anything", style=Style(color=FG2)),
    ]
    con.print(
        Panel(
            Group(*body_lines),
            box=box.SQUARE,
            border_style=Style(color=HAIR),
            padding=(1, 1),
            title=Text(" SCOPE ", style=Style(bold=True, color=FG)),
            title_align="left",
            subtitle=title,
            subtitle_align="left",
            width=min(w, 96),
        )
    )
    con.print()
    print_section(con, "Environment", w)
    for check in env_checks:
        mark = "✓" if check.ok else "!"
        style = Style(color=OK if check.ok else WARN) if colored else Style(bold=True)
        line = Text()
        line.append(f"  {mark} ", style=style)
        line.append(f"{check.name:<10}", style=Style(bold=True, color=FG) if colored else Style(bold=True))
        line.append(check.detail, style=Style(color=FG2))
        con.print(line)
    con.print()


def render_wizard_review(
    plan: WizardPlan,
    *,
    console: Console | None = None,
    width: int | None = None,
) -> None:
    colored = use_color() if console is None else bool(console.color_system)
    con = console or get_console(width=width)
    w = width or console_width(con)

    con.print()
    print_section(con, "Review", w)

    table = Table(box=None, show_header=False, pad_edge=False, padding=(0, 1))
    table.add_column("k", style=Style(color=FG3) if colored else None, width=14)
    table.add_column("v", style=Style(color=FG) if colored else None)

    agent_names = ", ".join(ADAPTER_DISPLAY_NAMES[a] for a in plan.adapters) or "(none)"
    table.add_row("Agents", agent_names)
    table.add_row("Profile", plan.profile.value)
    if AdapterId.CODEX in plan.adapters:
        trust = "yes (consent)" if plan.trust_codex else "no — leave untrusted"
        table.add_row("Codex trust", trust)
    if not plan.no_bar:
        bar = []
        if plan.launch_bar:
            bar.append("launch")
        if plan.login_bar:
            bar.append("login item")
        table.add_row("ScopeBar", ", ".join(bar) if bar else "skip")
    else:
        table.add_row("ScopeBar", "skip")
    if plan.wrap_shell:
        table.add_row("Wrap shell", "on")
    con.print(table)
    con.print()
    tip = Text("  Nothing has been written yet.", style=Style(color=FG2))
    con.print(tip)


def render_wizard_summary(
    plan: WizardPlan,
    results: list[ApplyResult],
    *,
    codex_trusted: bool,
    verify_ok: bool,
    console: Console | None = None,
    width: int | None = None,
) -> None:
    from scope.cli.wizard import undo_steps_for

    colored = use_color() if console is None else bool(console.color_system)
    con = console or get_console(width=width)
    w = width or console_width(con)

    con.print()
    print_section(con, "Summary", w)
    name_col = max(ADAPTER_NAME_COL, 14) + 1
    for result in results:
        name = ADAPTER_DISPLAY_NAMES.get(result.adapter, result.adapter.value)
        line = Text()
        line.append("  ✓ ", style=Style(bold=True, color=OK) if colored else Style(bold=True))
        line.append(
            f"{name:<{name_col}}",
            style=Style(bold=True, color=FG) if colored else Style(bold=True),
        )
        detail = f"profile={result.profile.value} · backup={result.backup_id}"
        line.append(detail, style=Style(color=FG2))
        con.print(line)

    if any(r.adapter.value == "codex" for r in results):
        trust_line = Text()
        if codex_trusted:
            trust_line.append("  ✓ ", style=Style(bold=True, color=OK) if colored else Style(bold=True))
            trust_line.append("Codex trust recorded", style=Style(color=FG))
        else:
            trust_line.append("  ! ", style=Style(bold=True, color=WARN) if colored else Style(bold=True))
            trust_line.append(
                "Codex trust skipped — hooks inactive until trusted",
                style=Style(color=FG2),
            )
        con.print(trust_line)

    verify_line = Text()
    if verify_ok:
        verify_line.append("  ✓ ", style=Style(bold=True, color=OK) if colored else Style(bold=True))
        verify_line.append("Verify passed", style=Style(color=FG))
    else:
        verify_line.append("  ! ", style=Style(bold=True, color=WARN) if colored else Style(bold=True))
        verify_line.append("Verify reported failures", style=Style(color=FG2))
    con.print(verify_line)

    con.print()
    print_section(con, "Undo", w)
    for step in undo_steps_for(results):
        if step.startswith("#"):
            con.print(Text(f"  {step}", style=Style(color=FG3)))
        else:
            con.print(Text("  ") + (cmd_chip(step) if colored else Text(step)))
    con.print()
