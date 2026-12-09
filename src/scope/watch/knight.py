"""Watch knight — ScopeBar half-block art via scope.ui.knight + mood machine."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from rich.text import Text

from scope.activity.query import _is_blocked
from scope.activity.severity import Severity, parse_severity, severity_rank
from scope.ui.knight import render_knight
from scope.ui.theme import DANGER, NEUTRAL, OK, SEV, WARN


class KnightMood(str, Enum):
    IDLE = "idle"
    BLOCK = "block"
    SEVERE = "severe"
    INACTIVE = "inactive"


@dataclass
class KnightMachine:
    """Idle / shield-raise / severe-flash / inactive — renders ui.knight poses."""

    mood: KnightMood = KnightMood.IDLE
    ticks_in_mood: int = 0
    flash_severity: str | None = None
    block_ticks: int = 12
    severe_ticks: int = 16
    inactive: bool = False

    def set_inactive(self, inactive: bool) -> None:
        self.inactive = inactive
        if inactive:
            self.mood = KnightMood.INACTIVE
            self.ticks_in_mood = 0
            self.flash_severity = None

    def on_event(self, event: dict[str, Any]) -> None:
        if self.inactive:
            return
        sev = parse_severity(str(event.get("severity") or "")) or Severity.HARMLESS
        blocked = _is_blocked(event)
        if sev == Severity.SEVERE or (
            blocked and severity_rank(sev) >= severity_rank(Severity.SEVERE)
        ):
            self.mood = KnightMood.SEVERE
            self.ticks_in_mood = 0
            self.flash_severity = Severity.SEVERE.value
            return
        if blocked and severity_rank(sev) >= severity_rank(Severity.MEDIUM):
            self.mood = KnightMood.BLOCK
            self.ticks_in_mood = 0
            self.flash_severity = sev.value

    def _visual(self) -> tuple[str, str, bool]:
        """pose, accent, dim."""
        if self.inactive or self.mood == KnightMood.INACTIVE:
            return "down", NEUTRAL, True
        if self.mood == KnightMood.SEVERE:
            return "shield_up", DANGER, False
        if self.mood == KnightMood.BLOCK:
            accent = SEV.get(self.flash_severity or "medium", WARN)
            return "shield_up", accent, False
        return "rest", OK, False

    def tick(self) -> str:
        """Advance mood timers; return plain (NO_COLOR) outline for tests/legacy."""
        self.advance()
        lines = self.render_lines(color=False)
        return "\n".join(line.plain for line in lines)

    def advance(self) -> None:
        """Advance mood timers without rendering (idle watch skips paint)."""
        self._advance()

    def _advance(self) -> None:
        if self.inactive or self.mood == KnightMood.INACTIVE:
            self.mood = KnightMood.INACTIVE
            return
        self.ticks_in_mood += 1
        if self.mood == KnightMood.BLOCK and self.ticks_in_mood >= self.block_ticks or self.mood == KnightMood.SEVERE and self.ticks_in_mood >= self.severe_ticks:
            self.mood = KnightMood.IDLE
            self.ticks_in_mood = 0
            self.flash_severity = None

    def render_lines(self, *, color: bool = True) -> list[Text]:
        pose, accent, dim = self._visual()
        return render_knight(accent, dim=dim, pose=pose, color=color)

    def render_text(self, *, color: bool = True) -> Text:
        """Paint the current pose — does not advance mood timers."""
        joined = Text()
        for i, line in enumerate(self.render_lines(color=color)):
            if i:
                joined.append("\n")
            joined.append_text(line)
        return joined
