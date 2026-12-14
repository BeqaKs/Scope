"""Pretty init/setup success — ON GUARD hero + checklist."""

from __future__ import annotations

from pathlib import Path

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.style import Style
from rich.table import Table
from rich.text import Text

from scope.adapters.base import ADAPTER_DISPLAY_NAMES, ADAPTER_NAME_COL, ApplyResult
from scope.ui.console import console_width, get_console, use_color
from scope.ui.headline import render_headline
from scope.ui.knight import KNIGHT_MIN_WIDTH, render_knight
from scope.ui.theme import FG, FG2, HAIR, OK
from scope.ui.widgets import cmd_chip, print_section, status_pill


def render_init_success(
    results: list[ApplyResult],
    *,
    next_step: str | None = None,
    console: Console | None = None,
    width: int | None = None,
) -> None:
    colored = use_color() if console is None else bool(console.color_system)
    con = console or get_console(width=width)
    w = width or console_width(con)
    n = len(results)
    # Denominator is the selected/installed set (not a hardcoded trio).
    total = max(n, 1)
    name_col = max(ADAPTER_NAME_COL, 14) + 1
    headline = "ON GUARD"
    accent = OK
    show_knight = colored and w >= KNIGHT_MIN_WIDTH
    head_lines = render_headline(headline, color=FG, width=w, use_color=colored)
    right = list(head_lines)
    right.append(Text(""))
    right.append(status_pill(f"Protected · {n} of {total} agents", accent, use_color=colored))
    right.append(Text(""))
    right.append(cmd_chip("Hooks installed. All quiet on the wall.") if colored else Text("Hooks installed."))

    if show_knight:
        art = Group(*render_knight(accent, pose="rest", color=True))
        grid = Table.grid(padding=(0, 3), expand=True)
        grid.add_column(width=22)
        grid.add_column(ratio=1)
        grid.add_row(art, Group(*right))
        body = grid
    else:
        body = Group(*right)

    con.print(
        Panel(
            body,
            box=box.SQUARE,
            border_style=Style(color=HAIR),
            padding=(1, 1),
            title=Text(" SCOPE ", style=Style(bold=True, color=FG)),
            title_align="left",
        )
    )
    con.print()
    print_section(con, "Installed", w)
    for result in results:
        name = ADAPTER_DISPLAY_NAMES.get(result.adapter, result.adapter.value)
        detail = f"{result.profile.value}"
        if result.wrote:
            files = ", ".join(Path(p).name for p in result.wrote[:3])
            detail = f"{files} · {result.profile.value}"
        mark = Text("✓ ", style=Style(bold=True, color=OK) if colored else Style(bold=True))
        line = Text()
        line.append_text(mark)
        line.append(
            f"{name:<{name_col}}",
            style=Style(bold=True, color=FG) if colored else Style(bold=True),
        )
        line.append(detail, style=Style(color=FG2))
        con.print(line)
    con.print()
    print_section(con, "Next", w)
    tip = next_step or "Open your agent and keep coding — Scope is on guard."
    con.print(
        Text("  ")
        + (cmd_chip(tip) if colored else Text(tip, style=Style(bold=True)))
    )
