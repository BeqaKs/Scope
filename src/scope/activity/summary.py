"""Activity summary helpers for watch header / menu-bar (read-only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scope.activity.probe import is_probe_event
from scope.activity.query import _is_blocked
from scope.activity.severity import Severity, parse_severity, severity_rank


@dataclass
class WatchSummary:
    total: int = 0
    by_severity: dict[str, int] = field(
        default_factory=lambda: {
            "harmless": 0,
            "medium": 0,
            "high": 0,
            "severe": 0,
        }
    )
    by_adapter: dict[str, int] = field(default_factory=dict)
    blocked: int = 0
    worst: str = "harmless"

    def as_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "by_severity": dict(self.by_severity),
            "by_adapter": dict(self.by_adapter),
            "blocked": self.blocked,
            "worst": self.worst,
        }


def event_adapter(event: dict[str, Any]) -> str:
    raw = event.get("adapter") or event.get("agent") or ""
    text = str(raw).strip().lower().replace("-", "_")
    if text in {"claude", "claude_code"}:
        return "claude_code"
    if text == "gemini":
        return "gemini_cli"
    if text in {"cursor", "codex"}:
        return text
    return text or "unknown"


def summarize_events(events: list[dict[str, Any]]) -> WatchSummary:
    usable = [e for e in events if not is_probe_event(e)]
    summary = WatchSummary(total=len(usable))
    worst_rank = -1
    for event in usable:
        sev = parse_severity(str(event.get("severity") or "")) or Severity.HARMLESS
        summary.by_severity[sev.value] = summary.by_severity.get(sev.value, 0) + 1
        rank = severity_rank(sev)
        if rank > worst_rank:
            worst_rank = rank
            summary.worst = sev.value
        adapter = event_adapter(event)
        summary.by_adapter[adapter] = summary.by_adapter.get(adapter, 0) + 1
        if _is_blocked(event):
            summary.blocked += 1
    return summary
