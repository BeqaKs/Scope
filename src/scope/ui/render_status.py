"""Pretty `scope status` — hero + severity + agents + last events."""

from __future__ import annotations

from typing import Any

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.style import Style
from rich.table import Table
from rich.text import Text

from scope import __version__
from scope.activity.query import query_activity
from scope.activity.summary import summarize_events
from scope.adapters.base import format_status_table
from scope.config.paths import ScopePaths
from scope.config.state import load_state
from scope.ui.console import console_width, get_console, use_color
from scope.ui.headline import render_headline
from scope.ui.humanize import (
    abbreviate_path,
    agent_name,
    collapse_events,
    event_detail,
    event_title,
    fix_note,
    relative_time,
)
from scope.ui.knight import KNIGHT_MIN_WIDTH, render_knight
from scope.ui.theme import DANGER, FG, FG2, FG3, HAIR, OK
from scope.ui.widgets import (
    BADGE_GAP,
    BADGE_WIDTH,
    agent_pills,
    print_section,
    severity_badge,
    severity_tiles,
    status_pill,
)
from scope.watch.protection import status_protection_snapshot


def _hero_state(snap) -> tuple[str, str, str, str, str, bool]:
    """headline, pill, speech, accent, pose, dim.

    Missing agents (not installed) are listed in the Agents row but do not force
    SHIELD DOWN — only inactive/failed, critical install-health failures, or
    nothing installed do.
    """
    agents = snap.agents
    total = len(agents) if agents else 0
    ok = sum(1 for a in agents if a.status == "ok")
    active_gap = [a for a in agents if a.status in {"inactive", "failed"}]
    if not agents or all(a.status == "missing" for a in agents):
        return (
            "SHIELD DOWN",
            f"Exposed · 0 of {total} agents",
            "Not installed. Run scope init",
            DANGER,
            "down",
            True,
        )
    if getattr(snap, "install_unhealthy", False):
        issue = (getattr(snap, "install_issues", None) or [None])[0]
        name = getattr(issue, "name", None) or "install"
        speech = f"Install unhealthy ({name}). Run scope doctor"
        return (
            "SHIELD DOWN",
            f"Install unhealthy · {ok} of {total} agents",
            speech,
            DANGER,
            "down",
            True,
        )
    if active_gap:
        bad = active_gap[0]
        speech = fix_note(bad.adapter, bad.status, bad.detail) or "Protection gap found. Run scope doctor"
        return (
            "SHIELD DOWN",
            f"Exposed · {ok} of {total} agents",
            speech,
            DANGER,
            "down",
            True,
        )
    return (
        "ON GUARD",
        f"Protected · {ok} of {total} agents",
        "",  # filled with blocked count below
        OK,
        "rest",
        False,
    )


def _last_events_from(
    events: list[dict[str, Any]], limit: int = 3
) -> list[tuple[dict[str, Any], int]]:
    # newest first; skip pure lifecycle noise so the strip shows real decisions
    lifecycle = {"apply_profile", "setup", "profile", "rollback", "uninstall"}
    filtered = [
        e
        for e in reversed(events)
        if str(e.get("type") or "") not in lifecycle or e.get("rule_id")
    ]
    if not filtered:
        filtered = list(reversed(events))
    return collapse_events(filtered)[:limit]


def _event_rows(rows: list[tuple[dict, int]], *, home: str, colored: bool) -> Table:
    table = Table(box=None, show_header=False, pad_edge=False, expand=True, padding=(0, 0))
    table.add_column("title", ratio=4, no_wrap=True, overflow="ellipsis")
    table.add_column("meta", width=22, justify="right", no_wrap=True)
    table.add_column("badge", width=BADGE_WIDTH + BADGE_GAP, justify="right", no_wrap=True)
    if not rows:
        table.add_row(Text("  Nothing in the last 24 hours.", style=Style(color=FG3)), Text(""), Text(""))
        return table
    for event, count in rows:
        sev = str(event.get("severity") or "harmless")
        title = Text()
        from scope.ui.theme import SEV

        title.append("● ", style=Style(color=SEV.get(sev, FG2)) if colored else Style())
        title.append(event_title(event), style=Style(bold=True, color=FG) if colored else Style(bold=True))
        if count > 1:
            title.append(f"  ×{count}", style=Style(color=FG2))
        meta = Text(
            f"{agent_name(str(event.get('adapter') or ''))} · {relative_time(str(event.get('ts') or '') or None)}",
            style=Style(color=FG3),
        )
        table.add_row(title, meta, severity_badge(sev, use_color=colored))
        detail = event_detail(event, home=home)
        if detail:
            table.add_row(Text("  " + detail, style=Style(color=FG3)), Text(""), Text(""))
    return table


def render_status(
    paths: ScopePaths,
    *,
    rows_matrix: list | None = None,
    verbose: bool = False,
    console: Console | None = None,
    width: int | None = None,
) -> None:
    colored = use_color() if console is None else bool(console.color_system)
    con = console or get_console(width=width)
    w = width or console_width(con)
    # Status skips the live hook probe (doctor still runs it); same agent pills.
    snap = status_protection_snapshot(paths)
    state = load_state(paths)
    profile = state.profile.value if state else "—"

    log = paths.logs_dir / "activity.jsonl"
    # One tail-read for severity strip + last-events (write path already redacts).
    activity_events = query_activity(log, limit=500, re_redact=False).events
    summary = summarize_events(activity_events)
    blocked = summary.blocked
    counts = summary.by_severity

    headline, pill, speech, accent, pose, dim = _hero_state(snap)
    if headline == "ON GUARD":
        speech = (
            "All quiet on the wall."
            if blocked == 0
            else f"Turned back {blocked} attempt{'s' if blocked != 1 else ''} in the last 24h."
        )

    show_knight = colored and w >= KNIGHT_MIN_WIDTH
    head_color = accent if dim else FG
    head_lines = render_headline(headline, color=head_color, width=w, use_color=colored)

    right_bits: list = list(head_lines)
    right_bits.append(Text(""))
    right_bits.append(status_pill(pill, accent, use_color=colored))
    right_bits.append(Text(""))
    from scope.ui.widgets import cmd_chip

    right_bits.append(cmd_chip(speech) if colored else Text(speech))

    if show_knight:
        art = Group(*render_knight(accent, dim=dim, pose=pose, color=True))
        grid = Table.grid(padding=(0, 3), expand=True)
        grid.add_column(width=22)
        grid.add_column(ratio=1)
        grid.add_row(art, Group(*right_bits))
        body: Any = grid
    else:
        body = Group(*right_bits)

    con.print(
        Panel(
            body,
            box=box.SQUARE,
            border_style=Style(color=accent if dim else HAIR),
            padding=(1, 1),
            title=Text(" SCOPE ", style=Style(bold=True, color=FG)),
            title_align="left",
        )
    )
    con.print()
    print_section(con, "Severity · 24h", w)
    con.print(severity_tiles(counts, use_color=colored))
    con.print()
    print_section(con, "Agents", w)
    # Always show three canonical agents
    by_key = {a.adapter: a for a in snap.agents}
    ordered = []
    for key, label in (("cursor", "Cursor"), ("claude", "Claude Code"), ("codex", "Codex")):
        # protection uses "claude" not claude_code
        a = by_key.get(key) or by_key.get("claude_code" if key == "claude" else key)
        if a:
            ordered.append((label, a.status))
        else:
            ordered.append((label, "missing"))
    core_keys = {"cursor", "claude", "claude_code", "codex"}
    ordered.extend((agent_name(a.adapter), a.status) for a in snap.agents if a.adapter not in core_keys)
    con.print(agent_pills(ordered, use_color=colored))
    for a in snap.agents:
        note = fix_note(a.adapter, a.status, a.detail)
        if note:
            con.print(Text("  ") + (cmd_chip(note) if colored else Text(note, style=Style(color=FG2))))
    con.print()
    print_section(con, "Watch · last 3", w)
    con.print(
        _event_rows(
            _last_events_from(activity_events),
            home=str(paths.home),
            colored=colored,
        )
    )
    con.print()
    home_disp = abbreviate_path(str(paths.scope_home), str(paths.home))
    footer = f"{__version__} · profile {profile} · {home_disp}"
    con.print(Text(footer, style=Style(color=FG3)))

    if verbose and rows_matrix is not None:
        con.print()
        print_section(con, "Capability matrix", w)
        # Plain matrix — keep honest labels for --verbose
        for line in format_status_table(rows_matrix).splitlines():
            con.print(Text(line, style=Style(color=FG2)))
