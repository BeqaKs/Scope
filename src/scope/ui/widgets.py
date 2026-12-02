"""Shared Rich widgets — section labels, pills, severity, cmd chips."""

from __future__ import annotations

from rich.console import Group, RenderableType
from rich.style import Style
from rich.table import Table
from rich.text import Text

from scope.ui.theme import (
    CARD,
    FG,
    FG2,
    FG3,
    HAIR,
    OK,
    SEV,
    agent_status_color,
    sev_style,
)


def section_label(label: str, width: int = 96) -> Text:
    """Single-line section header: 'AGENTS ────' cropped to width (no wrap leftovers)."""
    pad = f"{label.upper()} "
    # Keep one cell of margin so Rich never wraps a dangling '────' onto the next line.
    dash = max(0, width - len(pad) - 1)
    t = Text(overflow="ellipsis", no_wrap=True)
    t.append(pad, style=Style(bold=True, color=FG3))
    if dash:
        t.append("─" * dash, style=Style(color=HAIR))
    return t


def cmd_chip(sentence: str) -> Text:
    tokens = [
        "scope activity --min-severity medium",
        "scope watch",
        "scope status",
        "scope doctor",
        "scope verify",
        "scope init",
        "scope --help",
        "/hooks",
    ]
    out = Text()
    rest = sentence
    while rest:
        hit = None
        for tok in tokens:
            i = rest.find(tok)
            if i >= 0 and (hit is None or i < hit[0]):
                hit = (i, tok)
        if hit is None:
            out.append(rest, style=Style(color=FG2))
            break
        i, tok = hit
        if i:
            out.append(rest[:i], style=Style(color=FG2))
        out.append(tok, style=Style(bold=True, color=FG))
        rest = rest[i + len(tok) :]
    return out


def status_pill(text: str, accent: str, *, use_color: bool = True) -> Text:
    t = Text()
    if use_color:
        t.append("● ", style=Style(color=accent))
        t.append(text, style=Style(color=FG))
    else:
        t.append(f"* {text}")
    return t


def agent_pills(agents: list[tuple[str, str]], *, use_color: bool = True) -> Text:
    line = Text()
    for i, (name, status) in enumerate(agents):
        if i:
            line.append("   ")
        color = agent_status_color(status)
        if use_color:
            line.append("●", style=Style(color=color))
            line.append(f" {name}", style=Style(color=FG))
        else:
            line.append(f"* {name} ({status})")
    return line


def severity_tiles(counts: dict[str, int], *, use_color: bool = True) -> Table:
    """Four counts + colored names — no bgcolor filler bars."""
    table = Table(box=None, show_header=False, pad_edge=False, expand=True, padding=(0, 2))
    keys = ("harmless", "medium", "high", "severe")
    for k in keys:
        table.add_column(k, justify="left", ratio=1)
    cells = []
    for k in keys:
        cell = Text()
        n = counts.get(k, 0)
        cell.append(f"{n}\n", style=Style(bold=True, color=FG) if use_color else Style(bold=True))
        if use_color:
            cell.append(k.capitalize(), style=sev_style(k))
        else:
            cell.append(k.capitalize())
        cells.append(cell)
    table.add_row(*cells)
    return table


def severity_badge(sev: str, *, use_color: bool = True) -> Text:
    """Clean [HIGH] text badge — no background fill."""
    label = {"harmless": "HARMLESS", "medium": "MEDIUM", "high": "HIGH", "severe": "SEVERE"}.get(
        sev, sev.upper()
    )
    if use_color:
        return Text(f"[{label}]", style=sev_style(sev))
    return Text(f"[{label}]")


def truncate(text: str, width: int) -> str:
    if width <= 1 or len(text) <= width:
        return text
    if width <= 2:
        return text[:width]
    return text[: width - 1] + "…"
