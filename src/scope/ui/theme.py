"""ScopeBar Theme.swift palette for the terminal."""

from __future__ import annotations

from rich.style import Style

# Exact floats from macos/ScopeBar/Sources/ScopeBar/Theme.swift → hex
BG = "#1C1C1F"
CARD = "#252528"
HAIR = "#2A2A2E"
FG = "#EBEBEB"
FG2 = "#9E9E9E"
FG3 = "#6B6B6B"
OK = "#59C778"
WARN = "#E6AD33"
DANGER = "#EB544A"
NEUTRAL = "#8C8C8C"
SEV = {
    "harmless": "#9E9E9E",
    "medium": "#E8B233",
    "high": "#F2802E",
    "severe": "#ED4D45",
}

S_FG = Style(color=FG)
S_FG2 = Style(color=FG2)
S_FG3 = Style(color=FG3)
S_OK = Style(color=OK)
S_WARN = Style(color=WARN)
S_DANGER = Style(color=DANGER)
S_BOLD = Style(bold=True, color=FG)


def sev_style(name: str) -> Style:
    return Style(bold=True, color=SEV.get(name, FG2))


def agent_status_color(status: str) -> str:
    return {
        "ok": OK,
        "inactive": WARN,
        "failed": DANGER,
        "missing": NEUTRAL,
        "unknown": NEUTRAL,
    }.get(status, NEUTRAL)
