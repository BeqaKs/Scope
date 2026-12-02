"""Prominent state headlines — block banner when width allows."""

from __future__ import annotations

from rich.cells import cell_len
from rich.style import Style
from rich.text import Text

# 3×2 block glyphs. No medium-shade ░ (reads as a striped column in SVG/terminals).
# Each value is (top_row, bottom_row); columns must match.
GLYPHS: dict[str, tuple[str, str]] = {
    "A": ("▄▀█", "█▀█"),
    "C": ("█▀▀", "█▄▄"),
    "D": ("█▀▄", "█▄▀"),
    "E": ("█▀▀", "█▀▄"),
    "G": ("█▀▀", "█▄█"),
    "H": ("█▄█", "█▀█"),
    "I": ("█", "█"),
    "L": ("█  ", "█▄▄"),
    "N": ("█▄█", "█ █"),
    "O": ("█▀█", "█▄█"),
    "R": ("█▀█", "█▀▄"),
    "S": ("█▀▀", "▄▄█"),
    "T": ("▀█▀", " █ "),
    "U": ("█ █", "▀▄▀"),
    "W": ("█ █", "▀▄▀"),
    "!": ("█", "▄"),
    "'": ("▀", " "),
    " ": (" ", " "),
}

HEADLINES = ("ON GUARD", "SHIELD DOWN", "CAN'T SEE", "HOLD THE LINE!")

BANNER_MIN_WIDTH = 88


def banner_rows(text: str) -> list[str]:
    """Compose the two-row block banner for ``text`` (unknown chars → space)."""
    tops: list[str] = []
    bots: list[str] = []
    for i, ch in enumerate(text.upper()):
        if i and ch != " " and text[i - 1] != " ":
            tops.append(" ")
            bots.append(" ")
        top, bot = GLYPHS.get(ch, (" ", " "))
        if len(top) != len(bot):
            raise ValueError(f"glyph {ch!r} has uneven rows: {top!r} / {bot!r}")
        tops.append(top)
        bots.append(bot)
    return ["".join(tops), "".join(bots)]


# Frozen expected rows for unit tests (derived from GLYPHS).
BANNERS: dict[str, list[str]] = {h: banner_rows(h) for h in HEADLINES}


def render_headline(
    text: str,
    *,
    color: str,
    width: int,
    use_color: bool = True,
) -> list[Text]:
    """Block banner when it fits; otherwise the plain bold headline only."""
    style = Style(bold=True, color=color) if use_color else Style(bold=True)
    key = text.upper() if text.upper() in BANNERS else text
    banner = BANNERS.get(key) or BANNERS.get(text)
    if banner and width >= BANNER_MIN_WIDTH and use_color:
        need = max(cell_len(line) for line in banner)
        # knight (~20) + padding (~6) + banner must fit the console
        if need + 28 <= width:
            return [Text(line, style=style) for line in banner]
    return [Text(text, style=style)]
