"""Terminal knight sprite — placeholder unicode art for Phase 6b.

6c replaces frames via the same ``KnightFrames`` / ``KnightMachine`` API;
keep art here, not in the Textual app.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from scope.activity.query import _is_blocked
from scope.activity.severity import Severity, parse_severity, severity_rank


class KnightMood(str, Enum):
    IDLE = "idle"
    BLOCK = "block"
    SEVERE = "severe"
    INACTIVE = "inactive"


# Compact half-block art (~10 cols × 5 rows) — fits 80×24 with a side feed.
_IDLE_FRAMES: tuple[str, ...] = (
    "  ▄██▄  \n"
    " █◉ █◉█ \n"
    " ▐████▌ \n"
    "  ▀██▀  \n"
    "  /||\\  ",
    "  ▄██▄  \n"
    " █◉ █◉█ \n"
    " ▐████▌ \n"
    "  ▀██▀  \n"
    "  /||\\  ",
    "  ▄██▄  \n"
    " █◉ █◉█ \n"
    " ▐████▌ \n"
    " ▄▀██▀▄ \n"
    "  /||\\  ",
    "  ▄██▄  \n"
    " █◉ █◉█ \n"
    " ▐████▌ \n"
    "  ▀██▀  \n"
    "  /||\\  ",
)

_BLOCK_FRAMES: tuple[str, ...] = (
    "  ▄██▄  \n"
    " █◉ █◉█ \n"
    " ▐████▌▄\n"
    "  ▀██▀█▌\n"
    "  /||\\  ",
    "  ▄██▄  \n"
    " █◉ █◉█ \n"
    " ▐████▌█\n"
    "  ▀██▀██\n"
    "  /||\\  ",
    "  ▄██▄  \n"
    " █◉ █◉█ \n"
    " ▐████▌█\n"
    "  ▀██▀██\n"
    "  /||\\  ",
    "  ▄██▄  \n"
    " █◉ █◉█ \n"
    " ▐████▌▄\n"
    "  ▀██▀█▌\n"
    "  /||\\  ",
)

_SEVERE_FRAMES: tuple[str, ...] = (
    "  ▄██▄ !\n"
    " █◉ █◉█ \n"
    " ▐████▌█\n"
    "  ▀██▀██\n"
    "  /||\\  ",
    " !▄██▄  \n"
    " █◉ █◉█ \n"
    "█▐████▌ \n"
    "██▀██▀  \n"
    "  /||\\  ",
)

_INACTIVE_FRAME = (
    "  ▄··▄  \n"
    " ·-  -· \n"
    " ▐····▌ \n"
    "  ▀··▀  \n"
    "  .||.  "
)


@dataclass
class KnightFrames:
    idle: tuple[str, ...] = _IDLE_FRAMES
    block: tuple[str, ...] = _BLOCK_FRAMES
    severe: tuple[str, ...] = _SEVERE_FRAMES
    inactive: str = _INACTIVE_FRAME


@dataclass
class KnightMachine:
    """Idle / shield-raise / severe-flash / inactive state machine."""

    frames: KnightFrames = field(default_factory=KnightFrames)
    mood: KnightMood = KnightMood.IDLE
    frame_index: int = 0
    ticks_in_mood: int = 0
    flash_severity: str | None = None
    block_ticks: int = 12
    severe_ticks: int = 16
    inactive: bool = False

    def set_inactive(self, inactive: bool) -> None:
        self.inactive = inactive
        if inactive:
            self.mood = KnightMood.INACTIVE
            self.frame_index = 0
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
            self.frame_index = 0
            self.ticks_in_mood = 0
            self.flash_severity = Severity.SEVERE.value
            return
        if blocked and severity_rank(sev) >= severity_rank(Severity.MEDIUM):
            self.mood = KnightMood.BLOCK
            self.frame_index = 0
            self.ticks_in_mood = 0
            self.flash_severity = sev.value

    def tick(self) -> str:
        """Advance animation one step; return current multiline frame."""
        if self.inactive or self.mood == KnightMood.INACTIVE:
            self.mood = KnightMood.INACTIVE
            return self.frames.inactive

        self.ticks_in_mood += 1
        if self.mood == KnightMood.BLOCK:
            seq = self.frames.block
            self.frame_index = min(self.frame_index, len(seq) - 1)
            art = seq[self.frame_index % len(seq)]
            self.frame_index = (self.frame_index + 1) % len(seq)
            if self.ticks_in_mood >= self.block_ticks:
                self.mood = KnightMood.IDLE
                self.frame_index = 0
                self.ticks_in_mood = 0
                self.flash_severity = None
            return art
        if self.mood == KnightMood.SEVERE:
            seq = self.frames.severe
            art = seq[self.frame_index % len(seq)]
            self.frame_index = (self.frame_index + 1) % len(seq)
            if self.ticks_in_mood >= self.severe_ticks:
                self.mood = KnightMood.IDLE
                self.frame_index = 0
                self.ticks_in_mood = 0
                self.flash_severity = None
            return art

        self.mood = KnightMood.IDLE
        seq = self.frames.idle
        art = seq[self.frame_index % len(seq)]
        self.frame_index = (self.frame_index + 1) % len(seq)
        return art
