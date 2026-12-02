"""Prominent state headlines — block banner when width allows."""

from __future__ import annotations

from rich.style import Style
from rich.text import Text

from scope.ui.theme import FG

# Two-row block letters (fits ~88+ cols). Source glyphs are ASCII block elements.
BANNERS: dict[str, list[str]] = {
    "ON GUARD": [
        "█▀█ █▄░█   ▄▀█ █░█ ▄▀█ █▀█ █▀▄",
        "█▄█ █░▀█   █▀█ █▄█ █▀█ █▀▄ █▄▀",
    ],
    "SHIELD DOWN": [
        "█▀ █▄█ █ █▀▀ █░░ █▀▄   █▀▄ █▀█ █░█░█ █▄░█",
        "▄█ ░█░ █ ██▄ █▄▄ █▄▀   █▄▀ █▄█ ▀▄▀▄▀ █░▀█",
    ],
    "CAN'T SEE": [
        "█▀▀ ▄▀█ █▄░█ ▀█▀   █▀ █▀▀ █▀▀",
        "█▄▄ █▀█ █░▀█ ░█░   ▄█ ██▄ ██▄",
    ],
    "HOLD THE LINE!": [
        "█░█ █▀█ █░░ █▀▄   ▀█▀ █▄█ █▀▀   █░░ █ █▄░█ █▀▀",
        "█▀█ █▄█ █▄▄ █▄▀   ░█░ ░█░ ██▄   █▄▄ █ █░▀█ ██▄",
    ],
}

BANNER_MIN_WIDTH = 88


def render_headline(
    text: str,
    *,
    color: str,
    width: int,
    use_color: bool = True,
) -> list[Text]:
    """Return banner lines (when width allows) plus the plain bold headline."""
    style = Style(bold=True, color=color) if use_color else Style(bold=True)
    lines: list[Text] = []
    banner = BANNERS.get(text)
    if banner and width >= BANNER_MIN_WIDTH and use_color:
        need = max(len(line) for line in banner)
        if need + 28 <= width:  # knight ~22 + padding
            lines.extend(Text(line, style=style) for line in banner)
            lines.append(Text(""))
    lines.append(Text(text, style=style))
    return lines
