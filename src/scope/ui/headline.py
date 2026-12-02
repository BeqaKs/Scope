"""Prominent state headlines — 5×5 bitmap font as 3-row half-block banners."""

from __future__ import annotations

from rich.cells import cell_len
from rich.style import Style
from rich.text import Text

# 5×5 bitmaps: "X" = on, "." = off. Rendered as 3 terminal rows via ▀▄█.
BITMAPS: dict[str, tuple[str, str, str, str, str]] = {
    "A": (".XXX.", "X...X", "XXXXX", "X...X", "X...X"),
    "B": ("XXXX.", "X...X", "XXXX.", "X...X", "XXXX."),
    "C": (".XXXX", "X....", "X....", "X....", ".XXXX"),
    "D": ("XXXX.", "X...X", "X...X", "X...X", "XXXX."),
    "E": ("XXXXX", "X....", "XXXX.", "X....", "XXXXX"),
    "F": ("XXXXX", "X....", "XXXX.", "X....", "X...."),
    "G": (".XXXX", "X....", "X..XX", "X...X", ".XXX."),
    "H": ("X...X", "X...X", "XXXXX", "X...X", "X...X"),
    "I": ("XXXXX", "..X..", "..X..", "..X..", "XXXXX"),
    "J": ("..XXX", "...X.", "...X.", "X..X.", ".XX.."),
    "K": ("X...X", "X..X.", "XXX..", "X..X.", "X...X"),
    "L": ("X....", "X....", "X....", "X....", "XXXXX"),
    "M": ("X...X", "XX.XX", "X.X.X", "X...X", "X...X"),
    "N": ("X...X", "XX..X", "X.X.X", "X..XX", "X...X"),
    "O": (".XXX.", "X...X", "X...X", "X...X", ".XXX."),
    "P": ("XXXX.", "X...X", "XXXX.", "X....", "X...."),
    "Q": (".XXX.", "X...X", "X...X", "X..X.", ".XXXX"),
    "R": ("XXXX.", "X...X", "XXXX.", "X..X.", "X...X"),
    "S": (".XXXX", "X....", ".XXX.", "....X", "XXXX."),
    "T": ("XXXXX", "..X..", "..X..", "..X..", "..X.."),
    "U": ("X...X", "X...X", "X...X", "X...X", ".XXX."),
    "V": ("X...X", "X...X", "X...X", ".X.X.", "..X.."),
    "W": ("X...X", "X...X", "X.X.X", "XX.XX", "X...X"),
    "X": ("X...X", ".X.X.", "..X..", ".X.X.", "X...X"),
    "Y": ("X...X", ".X.X.", "..X..", "..X..", "..X.."),
    "Z": ("XXXXX", "...X.", "..X..", ".X...", "XXXXX"),
    "'": (".XX..", ".XX..", ".....", ".....", "....."),
    "!": ("..X..", "..X..", "..X..", ".....", "..X.."),
}

_HALF = {
    (True, True): "█",
    (True, False): "▀",
    (False, True): "▄",
    (False, False): " ",
}

LETTER_GAP = 1
WORD_GAP = 3
GLYPH_WIDTH = 5
GLYPH_PIXEL_ROWS = 5
BANNER_TERM_ROWS = 3
# knight (~22) + padding; used with banner cell width for fit checks
BANNER_SIDE_BUDGET = 28

HEADLINES = ("ON GUARD", "SHIELD DOWN", "CAN'T SEE", "HOLD THE LINE!")


def _pixel_on(ch: str) -> bool:
    return ch == "X"


def render_glyph(rows: tuple[str, str, str, str, str]) -> list[str]:
    """Pack 5 pixel rows into 3 half-block terminal rows (last row: upper only)."""
    if len(rows) != GLYPH_PIXEL_ROWS or any(len(r) != GLYPH_WIDTH for r in rows):
        raise ValueError(f"bitmap must be {GLYPH_WIDTH}×{GLYPH_PIXEL_ROWS}: {rows!r}")
    out: list[str] = []
    for upper_i, lower_i in ((0, 1), (2, 3), (4, None)):
        cells: list[str] = []
        for col in range(GLYPH_WIDTH):
            up = _pixel_on(rows[upper_i][col])
            lo = _pixel_on(rows[lower_i][col]) if lower_i is not None else False
            cells.append(_HALF[(up, lo)])
        out.append("".join(cells))
    return out


def banner_rows(text: str) -> list[str]:
    """Compose the three-row half-block banner for ``text``."""
    lines = ["", "", ""]
    prev_letter = False
    for ch in text.upper():
        if ch == " ":
            gap = " " * WORD_GAP
            for i in range(BANNER_TERM_ROWS):
                lines[i] += gap
            prev_letter = False
            continue
        bitmap = BITMAPS.get(ch)
        if bitmap is None:
            # Unknown → blank glyph-width column
            blank = " " * GLYPH_WIDTH
            glyph = [blank, blank, blank]
        else:
            glyph = render_glyph(bitmap)
        if prev_letter:
            for i in range(BANNER_TERM_ROWS):
                lines[i] += " " * LETTER_GAP
        for i in range(BANNER_TERM_ROWS):
            lines[i] += glyph[i]
        prev_letter = True
    return lines


BANNERS: dict[str, list[str]] = {h: banner_rows(h) for h in HEADLINES}


def banner_fits(text: str, width: int) -> bool:
    rows = BANNERS.get(text) or BANNERS.get(text.upper()) or banner_rows(text)
    need = max(cell_len(line) for line in rows)
    return need + BANNER_SIDE_BUDGET <= width


def render_headline(
    text: str,
    *,
    color: str,
    width: int,
    use_color: bool = True,
) -> list[Text]:
    """Half-block banner when it fits beside the knight; else plain bold headline."""
    style = Style(bold=True, color=color) if use_color else Style(bold=True)
    key = text if text in BANNERS else text.upper()
    banner = BANNERS.get(key) or BANNERS.get(text)
    if banner and use_color and banner_fits(key if key in BANNERS else text, width):
        return [Text(line, style=style) for line in banner]
    return [Text(text, style=style)]
