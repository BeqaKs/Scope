"""Humanized presentation helpers for ``scope watch`` (no Textual import)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from rich.style import Style
from rich.text import Text

from scope.activity.severity import Severity, parse_severity
from scope.ui.humanize import (
    agent_name,
    collapse_events,
    event_detail,
    event_title,
    relative_time,
)
from scope.ui.theme import DANGER, FG, FG2, FG3, NEUTRAL, OK, SEV, WARN, agent_status_color
from scope.ui.widgets import BADGE_WIDTH, severity_badge
from scope.watch.protection import ProtectionSnapshot

AGENT_DISPLAY = (
    ("cursor", "Cursor"),
    ("claude", "Claude Code"),
    ("codex", "Codex"),
)

SEVERITY_WHY = {
    "rule:default.allow": "Permitted by the default allow rule.",
    "rule:fs.protected": "Touched a protected path (credentials or system secrets).",
    "rule:fs.write_outside_workspace": "Tried to write outside the workspace.",
    "rule:shell.destructive": "Matched a destructive shell pattern.",
    "rule:shell.sensitive_path": "Shell command reached a sensitive path.",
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
    if active_gap:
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


def format_feed_row(
    event: dict[str, Any],
    count: int = 1,
    *,
    home: str = "",
    now: datetime | None = None,
    use_color: bool = True,
) -> Text:
    sev = str(event.get("severity") or "harmless")
    color = SEV.get(sev, FG2)
    row = Text()
    if use_color:
        row.append("● ", style=Style(color=color))
        row.append(event_title(event), style=Style(bold=True, color=FG))
    else:
        row.append(f"* {event_title(event)}")
    if count > 1:
        row.append(f"  ×{count}", style=Style(color=FG2))
    meta = f"{agent_name(str(event.get('adapter') or ''))} · {relative_time(str(event.get('ts') or '') or None, now=now)}"
    row.append("  ")
    row.append(meta, style=Style(color=FG3))
    # Pad so badge sits toward the right in wide terminals — ListView clips; keep compact.
    row.append(" ")
    badge = severity_badge(sev, use_color=use_color)
    row.append_text(badge)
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


def format_event_detail(
    event: dict[str, Any],
    *,
    home: str = "",
    now: datetime | None = None,
    use_color: bool = True,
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

    attempted = event_detail(event, home=home, max_len=72)
    if not attempted:
        path = event.get("path")
        cmd = event.get("command")
        if path:
            attempted = str(path)
        elif cmd:
            attempted = str(cmd)
    if attempted:
        out.append("Attempted: ", style=Style(color=FG3))
        out.append(attempted, style=Style(color=FG2))
        out.append("\n")

    agent = agent_name(str(event.get("adapter") or ""))
    when = relative_time(str(event.get("ts") or "") or None, now=now) or str(event.get("ts") or "")
    out.append("Agent: ", style=Style(color=FG3))
    out.append(agent, style=Style(color=FG))
    if when:
        out.append(f" · {when}", style=Style(color=FG3))
    out.append("\n")

    out.append("Severity: ", style=Style(color=FG3))
    out.append_text(severity_badge(sev, use_color=use_color))
    out.append("\n")
    out.append(_why_line(event), style=Style(color=FG2))
    out.append("\n")

    decision = str(event.get("permission") or event.get("effect") or "").lower()
    if event.get("blocked") is True and not decision:
        decision = "deny"
    if decision:
        out.append("Decision: ", style=Style(color=FG3))
        out.append(decision, style=Style(color=FG))
        out.append("\n")

    rule = str(event.get("rule_id") or "").strip()
    if rule:
        out.append("\n")
        out.append(f"rule_id: {rule}", style=Style(color=FG3))
    return out


def empty_state_message(min_severity: Severity) -> str:
    label = {
        Severity.HARMLESS: "harmless",
        Severity.MEDIUM: "Medium",
        Severity.HIGH: "High",
        Severity.SEVERE: "Severe",
    }.get(min_severity, min_severity.value)
    if min_severity == Severity.HARMLESS:
        return "All quiet. Nothing in the feed yet."
    return f"All quiet. Nothing above {label} in the last 24h."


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
