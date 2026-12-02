"""Block headline glyphs — every banner row must match the glyph map."""

from __future__ import annotations

from rich.text import Text

from scope.ui.headline import (
    BANNERS,
    GLYPHS,
    HEADLINES,
    banner_rows,
    render_headline,
)

# Frozen expected rows — update only when intentionally changing a glyph.
EXPECTED: dict[str, list[str]] = {
    "ON GUARD": [
        "█▀█ █▄█ █▀▀ █ █ ▄▀█ █▀█ █▀▄",
        "█▄█ █ █ █▄█ ▀▄▀ █▀█ █▀▄ █▄▀",
    ],
    "SHIELD DOWN": [
        "█▀▀ █▄█ █ █▀▀ █   █▀▄ █▀▄ █▀█ █ █ █▄█",
        "▄▄█ █▀█ █ █▀▄ █▄▄ █▄▀ █▄▀ █▄█ ▀▄▀ █ █",
    ],
    "CAN'T SEE": [
        "█▀▀ ▄▀█ █▄█ ▀ ▀█▀ █▀▀ █▀▀ █▀▀",
        "█▄▄ █▀█ █ █    █  ▄▄█ █▀▄ █▀▄",
    ],
    "HOLD THE LINE!": [
        "█▄█ █▀█ █   █▀▄ ▀█▀ █▄█ █▀▀ █   █ █▄█ █▀▀ █",
        "█▀█ █▄█ █▄▄ █▄▀  █  █▀█ █▀▄ █▄▄ █ █ █ █▀▄ ▄",
    ],
}


def test_g_is_not_a() -> None:
    assert GLYPHS["G"] != GLYPHS["A"]
    assert GLYPHS["G"] == ("█▀▀", "█▄█")
    assert GLYPHS["A"] == ("▄▀█", "█▀█")


def test_no_medium_shade_in_glyphs() -> None:
    for ch, (top, bot) in GLYPHS.items():
        assert "░" not in top and "░" not in bot, ch
        assert len(top) == len(bot), ch


def test_each_headline_matches_expected_rows() -> None:
    assert set(HEADLINES) == set(EXPECTED)
    for name in HEADLINES:
        rows = banner_rows(name)
        assert rows == EXPECTED[name], name
        assert BANNERS[name] == EXPECTED[name], name
        rendered = render_headline(name, color="#59C778", width=120, use_color=True)
        plains = [line.plain for line in rendered]
        assert plains == EXPECTED[name], name


def test_on_guard_g_not_a_shape() -> None:
    top, bot = banner_rows("ON GUARD")
    # G occupies columns after "ON " (7 chars of O+space+N+space = index of G start)
    # O=3, gap, N=3, gap → G starts at index 8
    g_top, g_bot = GLYPHS["G"]
    assert top[8:11] == g_top
    assert bot[8:11] == g_bot
    assert banner_rows("ON GUARD")[0] != banner_rows("ON AUARD")[0]


def test_wide_headline_omits_plain_duplicate() -> None:
    lines = render_headline("ON GUARD", color="#59C778", width=120, use_color=True)
    plains = [line.plain for line in lines]
    assert plains == EXPECTED["ON GUARD"]
    assert all(p != "ON GUARD" for p in plains)


def test_narrow_headline_is_plain_fallback() -> None:
    lines = render_headline("ON GUARD", color="#59C778", width=60, use_color=True)
    assert len(lines) == 1
    assert lines[0].plain == "ON GUARD"


def test_all_headline_glyphs_defined() -> None:
    needed = set()
    for name in HEADLINES:
        needed.update(ch for ch in name.upper() if ch != " ")
    missing = sorted(needed - set(GLYPHS))
    assert missing == [], missing
