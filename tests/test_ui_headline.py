"""5×5 bitmap headline font — exact glyph and banner rows."""

from __future__ import annotations

from scope.ui.headline import (
    BANNER_TERM_ROWS,
    BITMAPS,
    GLYPH_PIXEL_ROWS,
    GLYPH_WIDTH,
    HEADLINES,
    LETTER_GAP,
    WORD_GAP,
    banner_fits,
    banner_rows,
    render_glyph,
    render_headline,
)

# Frozen half-block rows per glyph (from BITMAPS via render_glyph).
GLYPH_ROWS: dict[str, list[str]] = {'A': ['▄▀▀▀▄', '█▀▀▀█', '▀   ▀'], 'B': ['█▀▀▀▄', '█▀▀▀▄', '▀▀▀▀ '], 'C': ['▄▀▀▀▀', '█    ', ' ▀▀▀▀'], 'D': ['█▀▀▀▄', '█   █', '▀▀▀▀ '], 'E': ['█▀▀▀▀', '█▀▀▀ ', '▀▀▀▀▀'], 'F': ['█▀▀▀▀', '█▀▀▀ ', '▀    '], 'G': ['▄▀▀▀▀', '█  ▀█', ' ▀▀▀ '], 'H': ['█   █', '█▀▀▀█', '▀   ▀'], 'I': ['▀▀█▀▀', '  █  ', '▀▀▀▀▀'], 'J': ['  ▀█▀', '▄  █ ', ' ▀▀  '], 'K': ['█  ▄▀', '█▀▀▄ ', '▀   ▀'], 'L': ['█    ', '█    ', '▀▀▀▀▀'], 'M': ['█▄ ▄█', '█ ▀ █', '▀   ▀'], 'N': ['█▄  █', '█ ▀▄█', '▀   ▀'], 'O': ['▄▀▀▀▄', '█   █', ' ▀▀▀ '], 'P': ['█▀▀▀▄', '█▀▀▀ ', '▀    '], 'Q': ['▄▀▀▀▄', '█  ▄▀', ' ▀▀▀▀'], 'R': ['█▀▀▀▄', '█▀▀█ ', '▀   ▀'], 'S': ['▄▀▀▀▀', ' ▀▀▀▄', '▀▀▀▀ '], 'T': ['▀▀█▀▀', '  █  ', '  ▀  '], 'U': ['█   █', '█   █', ' ▀▀▀ '], 'V': ['█   █', '▀▄ ▄▀', '  ▀  '], 'W': ['█   █', '█▄▀▄█', '▀   ▀'], 'X': ['▀▄ ▄▀', ' ▄▀▄ ', '▀   ▀'], 'Y': ['▀▄ ▄▀', '  █  ', '  ▀  '], 'Z': ['▀▀▀█▀', ' ▄▀  ', '▀▀▀▀▀'], "'": [' ██  ', '     ', '     '], '!': ['  █  ', '  ▀  ', '  ▀  ']}

# Frozen full headline banners.
EXPECTED: dict[str, list[str]] = {'ON GUARD': ['▄▀▀▀▄ █▄  █   ▄▀▀▀▀ █   █ ▄▀▀▀▄ █▀▀▀▄ █▀▀▀▄', '█   █ █ ▀▄█   █  ▀█ █   █ █▀▀▀█ █▀▀█  █   █', ' ▀▀▀  ▀   ▀    ▀▀▀   ▀▀▀  ▀   ▀ ▀   ▀ ▀▀▀▀ '], 'SHIELD DOWN': ['▄▀▀▀▀ █   █ ▀▀█▀▀ █▀▀▀▀ █     █▀▀▀▄   █▀▀▀▄ ▄▀▀▀▄ █   █ █▄  █', ' ▀▀▀▄ █▀▀▀█   █   █▀▀▀  █     █   █   █   █ █   █ █▄▀▄█ █ ▀▄█', '▀▀▀▀  ▀   ▀ ▀▀▀▀▀ ▀▀▀▀▀ ▀▀▀▀▀ ▀▀▀▀    ▀▀▀▀   ▀▀▀  ▀   ▀ ▀   ▀'], "CAN'T SEE": ['▄▀▀▀▀ ▄▀▀▀▄ █▄  █  ██   ▀▀█▀▀   ▄▀▀▀▀ █▀▀▀▀ █▀▀▀▀', '█     █▀▀▀█ █ ▀▄█         █      ▀▀▀▄ █▀▀▀  █▀▀▀ ', ' ▀▀▀▀ ▀   ▀ ▀   ▀         ▀     ▀▀▀▀  ▀▀▀▀▀ ▀▀▀▀▀'], 'HOLD THE LINE!': ['█   █ ▄▀▀▀▄ █     █▀▀▀▄   ▀▀█▀▀ █   █ █▀▀▀▀   █     ▀▀█▀▀ █▄  █ █▀▀▀▀   █  ', '█▀▀▀█ █   █ █     █   █     █   █▀▀▀█ █▀▀▀    █       █   █ ▀▄█ █▀▀▀    ▀  ', '▀   ▀  ▀▀▀  ▀▀▀▀▀ ▀▀▀▀      ▀   ▀   ▀ ▀▀▀▀▀   ▀▀▀▀▀ ▀▀▀▀▀ ▀   ▀ ▀▀▀▀▀   ▀  ']}


def test_bitmaps_are_readable_5x5() -> None:
    assert set("ABCDEFGHIJKLMNOPQRSTUVWXYZ") <= set(BITMAPS)
    assert "'" in BITMAPS and "!" in BITMAPS
    for ch, rows in BITMAPS.items():
        assert len(rows) == GLYPH_PIXEL_ROWS, ch
        for row in rows:
            assert len(row) == GLYPH_WIDTH, (ch, row)
            assert set(row) <= {".", "X"}, (ch, row)


def test_letter_shapes() -> None:
    # N: diagonal
    assert BITMAPS["N"] == ("X...X", "XX..X", "X.X.X", "X..XX", "X...X")
    # W: middle stroke rising from the bottom
    assert BITMAPS["W"][2] == "X.X.X"
    assert BITMAPS["W"][3] == "XX.XX"
    assert BITMAPS["W"] != BITMAPS["V"]
    # E: three bars, open right
    assert BITMAPS["E"] == ("XXXXX", "X....", "XXXX.", "X....", "XXXXX")
    assert BITMAPS["E"] != BITMAPS["R"]
    # G: inner bar
    assert BITMAPS["G"][2] == "X..XX"
    # N ≠ H
    assert BITMAPS["N"] != BITMAPS["H"]


def test_every_glyph_exact_halfblock_rows() -> None:
    assert set(GLYPH_ROWS) == set(BITMAPS)
    for ch, rows in BITMAPS.items():
        rendered = render_glyph(rows)
        assert rendered == GLYPH_ROWS[ch], ch
        assert len(rendered) == BANNER_TERM_ROWS
        assert all(len(r) == GLYPH_WIDTH for r in rendered)


def test_spacing_constants() -> None:
    assert LETTER_GAP == 1
    assert WORD_GAP == 3


def test_each_headline_matches_expected_rows() -> None:
    assert set(HEADLINES) == set(EXPECTED)
    for name in HEADLINES:
        rows = banner_rows(name)
        assert rows == EXPECTED[name], name
        assert len(rows) == BANNER_TERM_ROWS
        assert len({len(r) for r in rows}) == 1
        rendered = render_headline(name, color="#59C778", width=120, use_color=True)
        plains = [line.plain for line in rendered]
        assert plains == EXPECTED[name], name


def test_word_gaps_are_three_cells() -> None:
    for name in HEADLINES:
        if " " not in name:
            continue
        top = banner_rows(name)[0]
        words = name.split(" ")
        # first glyph of word0 ends, then WORD_GAP blanks, then first glyph of word1
        w0 = render_glyph(BITMAPS[words[0][0].upper()])[0]
        # Build prefix of first word to find boundary more reliably:
        parts: list[str] = []
        for i, ch in enumerate(words[0].upper()):
            if i:
                parts.append(" " * LETTER_GAP)
            parts.append(render_glyph(BITMAPS[ch])[0])
        left = "".join(parts)
        right0 = render_glyph(BITMAPS[words[1][0].upper()])[0]
        assert left + (" " * WORD_GAP) + right0 in top, name


def test_wide_headline_omits_plain_duplicate() -> None:
    lines = render_headline("ON GUARD", color="#59C778", width=120, use_color=True)
    plains = [line.plain for line in lines]
    assert plains == EXPECTED["ON GUARD"]
    assert all(p != "ON GUARD" for p in plains)


def test_narrow_headline_is_plain_fallback() -> None:
    lines = render_headline("ON GUARD", color="#59C778", width=60, use_color=True)
    assert len(lines) == 1
    assert lines[0].plain == "ON GUARD"


def test_fit_matrix() -> None:
    assert banner_fits("ON GUARD", 80)
    assert banner_fits("CAN'T SEE", 80)
    assert not banner_fits("SHIELD DOWN", 80)
    assert not banner_fits("HOLD THE LINE!", 80)
    assert banner_fits("SHIELD DOWN", 120)
    assert banner_fits("HOLD THE LINE!", 120)


def test_shield_down_at_80_falls_back_to_plain() -> None:
    lines = render_headline("SHIELD DOWN", color="#EB544A", width=80, use_color=True)
    assert len(lines) == 1
    assert lines[0].plain == "SHIELD DOWN"
