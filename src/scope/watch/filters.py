"""Pure filter state for ``scope watch`` (no Textual dependency)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scope.activity.severity import Severity, meets_min_severity, parse_severity
from scope.activity.summary import event_adapter

ADAPTER_CYCLE: tuple[str | None, ...] = (
    None,
    "cursor",
    "claude_code",
    "codex",
    "devin",
    "cline",
    "gemini_cli",
    "copilot",
    "kiro",
)
SEVERITY_CYCLE: tuple[Severity, ...] = (
    Severity.HARMLESS,
    Severity.MEDIUM,
    Severity.HIGH,
    Severity.SEVERE,
)


@dataclass
class WatchFilters:
    adapter: str | None = None
    min_severity: Severity = Severity.MEDIUM
    rule_id: str = ""
    text: str = ""

    def cycle_adapter(self) -> None:
        try:
            idx = ADAPTER_CYCLE.index(self.adapter)
        except ValueError:
            idx = 0
        self.adapter = ADAPTER_CYCLE[(idx + 1) % len(ADAPTER_CYCLE)]

    def cycle_severity(self) -> None:
        try:
            idx = SEVERITY_CYCLE.index(self.min_severity)
        except ValueError:
            idx = 0
        self.min_severity = SEVERITY_CYCLE[(idx + 1) % len(SEVERITY_CYCLE)]

    def clear(self) -> None:
        self.adapter = None
        self.min_severity = Severity.MEDIUM
        self.rule_id = ""
        self.text = ""

    def describe(self) -> str:
        bits = [
            f"adapter={self.adapter or 'all'}",
            f"min={self.min_severity.value}",
        ]
        if self.rule_id:
            bits.append(f"rule~{self.rule_id}")
        if self.text:
            bits.append(f"/{self.text}")
        return " ".join(bits)


def event_matches(event: dict[str, Any], filters: WatchFilters) -> bool:
    if filters.adapter and event_adapter(event) != filters.adapter:
        return False
    if not meets_min_severity(event, filters.min_severity):
        return False
    if filters.rule_id:
        rule = str(event.get("rule_id") or "")
        if filters.rule_id.lower() not in rule.lower():
            return False
    if filters.text:
        blob = " ".join(
            str(event.get(k) or "")
            for k in (
                "type",
                "rule_id",
                "reason",
                "severity_reason",
                "command",
                "path",
                "detail",
                "user_message",
                "adapter",
                "agent",
            )
        ).lower()
        if filters.text.lower() not in blob:
            return False
    return True


def filter_events(
    events: list[dict[str, Any]], filters: WatchFilters
) -> list[dict[str, Any]]:
    return [e for e in events if event_matches(e, filters)]


def severity_style_name(severity: str | Severity | None) -> str:
    sev = severity if isinstance(severity, Severity) else parse_severity(str(severity or ""))
    if sev is None:
        return "sev-unknown"
    return f"sev-{sev.value}"


SEVERITY_COLORS: dict[str, str] = {
    "harmless": "#9E9E9E",
    "medium": "#E8B233",
    "high": "#F2802E",
    "severe": "#ED4D45",
    "unknown": "#888888",
}
