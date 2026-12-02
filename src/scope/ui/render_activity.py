"""Pretty `scope activity` — humanized, collapsed, severity badges."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from rich.console import Console
from rich.style import Style
from rich.table import Table
from rich.text import Text

from scope.activity.query import ActivityQueryResult, format_activity_text
from scope.config.paths import ScopePaths
from scope.ui.console import console_width, get_console, use_color
from scope.ui.humanize import (
    agent_name,
    collapse_events,
    event_detail,
    event_title,
    parse_ts,
    relative_time,
)
from scope.ui.theme import FG, FG2, FG3, HAIR, SEV
from scope.ui.widgets import BADGE_GAP, BADGE_WIDTH, print_section, severity_badge


def _day_bucket(ts: str | None, *, now: datetime) -> str:
    dt = parse_ts(ts)
    if dt is None:
        return "EARLIER"
    local_now = now.astimezone(dt.tzinfo) if dt.tzinfo else now
    d = dt.date()
    n = local_now.date()
    delta = (n - d).days
    if delta <= 0:
        return "TODAY"
    if delta == 1:
        return "YESTERDAY"
    return "EARLIER"


def render_activity(
    paths: ScopePaths,
    result: ActivityQueryResult,
    *,
    console: Console | None = None,
    width: int | None = None,
    plain: bool = False,
) -> None:
    if plain or not use_color() and console is None:
        # Still humanize when NO_COLOR — just no ANSI. Use same layout via force.
        pass
    colored = use_color() if console is None else bool(console.color_system)
    con = console or get_console(width=width, force_color=colored)
    w = width or console_width(con)
    home = str(paths.home)
    now = datetime.now(timezone.utc)

    # query_activity returns chronological; show newest first
    events = list(reversed(result.events))
    collapsed = collapse_events(events)
    raw_n = len(result.events)
    row_n = len(collapsed)

    print_section(con, "Watch log", w)
    if not collapsed:
        con.print(Text("  No events.", style=Style(color=FG3)))
        con.print()
        con.print(
            Text(
                f"0 rows · {result.lines_ok} ok lines · bad={result.lines_bad}",
                style=Style(color=FG3),
            )
        )
        return

    buckets: dict[str, list[tuple[dict[str, Any], int]]] = {}
    order = ["TODAY", "YESTERDAY", "EARLIER"]
    for event, count in collapsed:
        b = _day_bucket(str(event.get("ts") or "") or None, now=now)
        buckets.setdefault(b, []).append((event, count))

    for bucket in order:
        rows = buckets.get(bucket) or []
        if not rows:
            continue
        con.print(Text(f" {bucket} ", style=Style(bold=True, color=FG3)))
        table = Table(box=None, show_header=False, pad_edge=False, expand=True, padding=(0, 0))
        table.add_column("title", ratio=4, no_wrap=True, overflow="ellipsis")
        table.add_column("meta", width=22, justify="right", no_wrap=True)
        table.add_column("badge", width=BADGE_WIDTH + BADGE_GAP, justify="right", no_wrap=True)
        for event, count in rows:
            sev = str(event.get("severity") or "harmless")
            title = Text()
            title.append("● ", style=Style(color=SEV.get(sev, FG2)) if colored else Style())
            title.append(
                event_title(event),
                style=Style(bold=True, color=FG) if colored else Style(bold=True),
            )
            if count > 1:
                title.append(f"  ×{count}", style=Style(color=FG2))
            meta = Text(
                f"{agent_name(str(event.get('adapter') or ''))} · "
                f"{relative_time(str(event.get('ts') or '') or None, now=now)}",
                style=Style(color=FG3),
            )
            table.add_row(title, meta, severity_badge(sev, use_color=colored))
            detail = event_detail(event, home=home)
            if detail:
                table.add_row(Text("  " + detail, style=Style(color=FG3)), Text(""), Text(""))
        con.print(table)
        con.print()

    con.print(
        Text.assemble(
            Text(f"{row_n} rows · collapsed · {raw_n} raw  ·  ", style=Style(color=FG3)),
            Text("filters: ", style=Style(color=FG3)),
            Text("--min-severity", style=Style(color=FG2)),
            Text("  ", style=Style(color=FG3)),
            Text("--adapter", style=Style(color=FG2)),
            Text("  ", style=Style(color=FG3)),
            Text("--since", style=Style(color=FG2)),
        )
    )


def render_activity_plain(result: ActivityQueryResult) -> str:
    """Legacy pipe format retained for explicit callers / tests if needed."""
    return format_activity_text(result)
