"""Humanized presentation helpers for ``scope watch`` (no Textual import)."""

from __future__ import annotations

import textwrap
from datetime import datetime
from typing import Any

from rich.cells import cell_len
from rich.style import Style
from rich.text import Text

from scope.activity.severity import Severity, parse_severity
from scope.ui.headline import BANNER_SIDE_BUDGET, banner_fits, render_headline
from scope.ui.humanize import (
    abbreviate_path,
    agent_name,
    collapse_events,
    event_detail,
    event_title,
    relative_time,
)
from scope.ui.theme import BG, DANGER, FG, FG2, FG3, OK, SEV, agent_status_color, sev_style
from scope.ui.widgets import BADGE_GAP, BADGE_WIDTH, severity_badge
from scope.watch.protection import ProtectionSnapshot

AGENT_DISPLAY = (
    ("cursor", "Cursor"),
    ("claude", "Claude Code"),
    ("codex", "Codex"),
)

# Attempted / Agent / Severity / Why / Decision / Rule — pad labels to this width
# ("Attempted:" is 10 chars; +1 keeps a space before the value).
DETAIL_LABEL_WIDTH = 11
# Feed columns (match activity/status): meta + badge sit on the right.
FEED_META_WIDTH = 22

SEVERITY_WHY = {
    "rule:default.allow": "Permitted by the default allow rule.",
    "rule:fs.protected": "Touched a protected path (credentials or system secrets).",
    "rule:fs.write_outside_workspace": "Tried to write outside the workspace.",
    "rule:shell.destructive": "Matched a destructive shell pattern.",
    "rule:shell.sensitive_path": "Shell command reached a sensitive path.",
    "rule:shell.secret_read": "Shell command named a secret path as an argument.",
    "rule:shell.obfuscated_exec": "Looked like an obfuscated command.",
    "rule:net.default_deny": "Network access is denied by policy.",
    "protection_inactive": "Protection is inactive for this agent.",
    "exfil_shape": "Matched an exfiltration-shaped pattern.",
    "burst_high": "Many high-severity denials in a short window.",
}


def watch_headline(
    snap: ProtectionSnapshot,
    events: list[dict[str, Any]],
) -> tuple[str, str, str, bool]:
    """Return (headline, accent, pose, dim) for the watch hero."""
    agents = snap.agents
    active_gap = [a for a in agents if a.status in {"inactive", "failed"}]
    if not agents or all(a.status == "missing" for a in agents):
        return "SHIELD DOWN", DANGER, "down", True
    if getattr(snap, "install_unhealthy", False) or active_gap:
        return "SHIELD DOWN", DANGER, "down", True
    severeish = [
        e
        for e in events
        if str(e.get("severity") or "") in {"high", "severe"}
        and (
            e.get("blocked") is True
            or str(e.get("permission") or e.get("effect") or "").lower() == "deny"
        )
    ]
    if severeish:
        return "HOLD THE LINE!", DANGER, "shield_up", False
    return "ON GUARD", OK, "rest", False


def headline_available_width(terminal_width: int, *, knight_cols: int = 22) -> int:
    """Columns left for the banner after the knight column + padding."""
    return max(20, terminal_width - knight_cols - 2)


def watch_headline_rows(
    text: str,
    *,
    color: str,
    terminal_width: int,
    use_color: bool = True,
    knight_cols: int = 22,
) -> list[Text]:
    """Exact ``render_headline`` rows sized for the watch hero column."""
    avail = headline_available_width(terminal_width, knight_cols=knight_cols)
    # banner_fits adds BANNER_SIDE_BUDGET; pass avail + budget so the check is
    # against the real hero-meta width.
    return render_headline(
        text,
        color=color,
        width=avail + BANNER_SIDE_BUDGET,
        use_color=use_color,
    )


def textual_headline_rows(rows: list[Text]) -> list[Text]:
    """Textual/SVG-safe copy of banner rows.

    Textual's SVG exporter drops ASCII spaces (collapsing letter gaps). Emit
    NBSP cells with an explicit bgcolor so each column keeps a one-cell advance
    — plain content still normalizes back to the ``headline.py`` strings.
    """
    return [_textual_banner_row(row) for row in rows]


def _textual_banner_row(row: Text) -> Text:
    if not row.plain:
        return row
    base = row.style or row.get_style_at_offset(0)
    # Force bgcolor so blank cells are painted (and kept) in Textual SVG.
    style = Style(color=base.color, bgcolor=BG, bold=bool(base.bold))
    out = Text()
    for ch in row.plain:
        out.append("\u00a0" if ch == " " else ch, style=style)
    return out


def normalize_headline_plain(text: str) -> str:
    """Map Textual NBSP cells back to ASCII spaces for comparisons."""
    return text.replace("\u00a0", " ")


def agent_pills_text(snap: ProtectionSnapshot, *, use_color: bool = True) -> Text:
    by = {a.adapter: a for a in snap.agents}
    line = Text()
    for i, (key, label) in enumerate(AGENT_DISPLAY):
        if i:
            line.append("  ")
        agent = by.get(key)
        status = agent.status if agent else "missing"
        color = agent_status_color(status)
        if use_color:
            line.append("●", style=Style(color=color))
            line.append(f" {label}", style=Style(color=FG))
        else:
            line.append(f"* {label} ({status})")
    return line


def severity_strip_text(counts: dict[str, int], *, use_color: bool = True) -> Text:
    line = Text()
    keys = ("harmless", "medium", "high", "severe")
    for i, key in enumerate(keys):
        if i:
            line.append(" · ", style=Style(color=FG3))
        n = counts.get(key, 0)
        label = key.capitalize()
        if use_color:
            line.append(f"{label} ", style=Style(color=SEV.get(key, FG2)))
            line.append(str(n), style=Style(bold=True, color=FG))
        else:
            line.append(f"{label} {n}")
    return line


def filter_hint_text(hidden: int) -> Text:
    """Top-right hint when harmless events are filtered out."""
    if hidden <= 0:
        return Text("")
    return Text(
        f"hiding {hidden} harmless · s to show",
        style=Style(color=FG3),
    )


def _clip_cells(text: str, max_cells: int) -> str:
    """Truncate ``text`` to ``max_cells``, appending … when clipped."""
    if max_cells <= 0:
        return ""
    if cell_len(text) <= max_cells:
        return text
    if max_cells == 1:
        return "…"
    keep = max_cells - 1
    used = 0
    end = 0
    for i, ch in enumerate(text):
        w = cell_len(ch)
        if used + w > keep:
            break
        used += w
        end = i + 1
    return text[:end] + "…"


def format_feed_row(
    event: dict[str, Any],
    count: int = 1,
    *,
    home: str = "",
    now: datetime | None = None,
    use_color: bool = True,
    row_width: int = 72,
) -> Text:
    """Flexible title + fixed meta column + fixed right-aligned severity badge.

    Layout (right edges fixed across rows)::

        <title…  ×N> <pad> <meta rjust META> <gap> <badge rjust BADGE>

    ``×N`` is reserved before truncating the title phrase. Total plain length is
    always ``row_width`` so ] edges share a column.
    """
    sev = str(event.get("severity") or "harmless")
    color = SEV.get(sev, FG2)
    phrase = event_title(event)
    repeat = f"  ×{count}" if count > 1 else ""

    agent = agent_name(str(event.get("adapter") or "")).strip()
    when = relative_time(str(event.get("ts") or "") or None, now=now).strip()
    meta = f"{agent} · {when}" if when else agent
    if cell_len(meta) > FEED_META_WIDTH:
        meta = _clip_cells(meta, FEED_META_WIDTH)
    meta_padded = meta.rjust(FEED_META_WIDTH)
    badge = severity_badge(sev, use_color=use_color)

    right_cols = FEED_META_WIDTH + BADGE_GAP + BADGE_WIDTH
    title_budget = max(10, row_width - right_cols)
    bullet = "● " if use_color else "* "
    # Reserve the repeat suffix first so ×N is never eaten by truncation.
    phrase_budget = max(1, title_budget - cell_len(bullet) - cell_len(repeat))
    phrase_shown = _clip_cells(phrase, phrase_budget)

    title = Text()
    if use_color:
        title.append(bullet, style=Style(color=color))
        title.append(phrase_shown, style=Style(bold=True, color=FG))
        if repeat:
            title.append(repeat, style=Style(color=FG2))
    else:
        title.append(f"{bullet}{phrase_shown}{repeat}")
    title_len = cell_len(title.plain)
    pad = max(0, title_budget - title_len)

    row = Text()
    row.append_text(title)
    if pad:
        row.append(" " * pad)
    if use_color:
        row.append(meta_padded, style=Style(color=FG3))
    else:
        row.append(meta_padded)
    row.append(" " * BADGE_GAP)
    row.append_text(badge)
    # Guarantee fixed width (trailing pad if badge/meta used fewer cells).
    trailing = row_width - cell_len(row.plain)
    if trailing > 0:
        row.append(" " * trailing)
    return row


def _why_line(event: dict[str, Any]) -> str:
    reason = str(event.get("severity_reason") or "").strip()
    if reason in SEVERITY_WHY:
        return SEVERITY_WHY[reason]
    if reason.startswith("rule:"):
        rule = reason[5:]
        mapped = SEVERITY_WHY.get(f"rule:{rule}")
        if mapped:
            return mapped
        return f"Matched rule {rule}."
    if reason.startswith("allow:"):
        return "Allowed by policy."
    if reason:
        return reason.replace("_", " ")
    detail = str(event.get("reason") or event.get("detail") or "").strip()
    return detail or "No further detail."


def severity_pill(sev: str, *, use_color: bool = True) -> Text:
    """Compact ``[HIGH]`` pill — no leading pad (unlike the feed badge)."""
    label = {
        "harmless": "HARMLESS",
        "medium": "MEDIUM",
        "high": "HIGH",
        "severe": "SEVERE",
    }.get(sev, sev.upper())
    token = f"[{label}]"
    if use_color:
        return Text(token, style=sev_style(sev))
    return Text(token)


def _detail_label(label: str, *, use_color: bool) -> Text:
    padded = f"{label}:".ljust(DETAIL_LABEL_WIDTH)
    if use_color:
        return Text(padded, style=Style(color=FG3))
    return Text(padded)


def _append_labeled_value(
    out: Text,
    label: str,
    value: str | Text,
    *,
    use_color: bool,
    value_style: Style | None = None,
    value_width: int = 40,
) -> None:
    """Label + value with hang-indent so wraps stay under the value column."""
    out.append_text(_detail_label(label, use_color=use_color))
    style = value_style or (Style(color=FG2) if use_color else Style())
    if isinstance(value, Text):
        # Single-line rich value (severity pill) — no wrap.
        out.append_text(value)
        out.append("\n")
        return
    width = max(8, value_width)
    lines = textwrap.wrap(
        value,
        width=width,
        break_long_words=True,
        break_on_hyphens=True,
    ) or [""]
    hang = " " * DETAIL_LABEL_WIDTH
    for i, line in enumerate(lines):
        if i:
            out.append("\n")
            out.append(hang)
        out.append(line, style=style)
    out.append("\n")


def format_event_detail(
    event: dict[str, Any],
    *,
    home: str = "",
    now: datetime | None = None,
    use_color: bool = True,
    value_width: int = 40,
) -> Text:
    """Humanized detail pane for the highlighted event."""
    sev = str(event.get("severity") or "harmless")
    out = Text()
    title = event_title(event)
    if use_color:
        out.append(title, style=Style(bold=True, color=FG))
    else:
        out.append(title)
    out.append("\n")

    attempted = event_detail(event, home=home, max_len=max(24, value_width + 20))
    if not attempted:
        path = event.get("path")
        cmd = event.get("command")
        if path:
            attempted = abbreviate_path(str(path), home)
        elif cmd:
            attempted = abbreviate_path(str(cmd), home)
    if attempted:
        _append_labeled_value(
            out,
            "Attempted",
            attempted,
            use_color=use_color,
            value_style=Style(color=FG2) if use_color else Style(),
            value_width=value_width,
        )

    agent = agent_name(str(event.get("adapter") or "")).strip()
    when = (
        relative_time(str(event.get("ts") or "") or None, now=now)
        or str(event.get("ts") or "")
    ).strip()
    agent_value = f"{agent} · {when}" if when else agent
    _append_labeled_value(
        out,
        "Agent",
        agent_value,
        use_color=use_color,
        value_style=Style(color=FG) if use_color else Style(),
        value_width=value_width,
    )

    _append_labeled_value(
        out,
        "Severity",
        severity_pill(sev, use_color=use_color),
        use_color=use_color,
        value_width=value_width,
    )

    _append_labeled_value(
        out,
        "Why",
        _why_line(event),
        use_color=use_color,
        value_style=Style(color=FG2) if use_color else Style(),
        value_width=value_width,
    )

    decision = str(event.get("permission") or event.get("effect") or "").lower()
    if event.get("blocked") is True and not decision:
        decision = "deny"
    if decision:
        _append_labeled_value(
            out,
            "Decision",
            decision,
            use_color=use_color,
            value_style=Style(color=FG) if use_color else Style(),
            value_width=value_width,
        )

    rule = str(event.get("rule_id") or "").strip()
    rule_name = str(event.get("rule_name") or "").strip()
    if rule:
        rule_display = f"{rule} ({rule_name})" if rule_name else rule
        _append_labeled_value(
            out,
            "Rule",
            rule_display,
            use_color=use_color,
            value_style=Style(color=FG3) if use_color else Style(),
            value_width=value_width,
        )
    return out


def empty_state_message(min_severity: Severity) -> str:
    if min_severity == Severity.HARMLESS:
        return "All quiet. Nothing in the feed yet."
    label = {
        Severity.MEDIUM: "Medium",
        Severity.HIGH: "High",
        Severity.SEVERE: "Severe",
    }.get(min_severity, min_severity.value.capitalize())
    return f"All quiet. Nothing at {label} or above in the last 24h."


def empty_state_hint(min_severity: Severity) -> str:
    if min_severity == Severity.HARMLESS:
        return ""
    return "press s to show harmless events"


def collapsed_feed(
    events: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], int]]:
    """Newest-first collapse for the watch list."""
    newest_first = list(reversed(events))
    return collapse_events(newest_first)


def hidden_harmless_count(events: list[dict[str, Any]], min_severity: Severity) -> int:
    if min_severity == Severity.HARMLESS:
        return 0
    n = 0
    for event in events:
        sev = parse_severity(str(event.get("severity") or ""))
        if sev == Severity.HARMLESS:
            n += 1
    return n


def headline_plain_rows(rows: list[Text]) -> list[str]:
    return [row.plain for row in rows]


# Re-export for tests that check fit math.
__all_fit_helpers__ = (banner_fits, cell_len, BADGE_WIDTH)
