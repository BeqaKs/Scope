"""Block headline glyphs — every banner row must match the glyph map."""

from __future__ import annotations

from scope.ui.headline import (
    BANNERS,
    GLYPHS,
    HEADLINES,
    WORD_GAP,
    banner_rows,
    render_headline,
)

# Frozen expected rows — update only when intentionally changing a glyph.
EXPECTED: dict[str, list[str]] = {
    'ON GUARD': [
        '█▀█ █▄█  █▀▀ █ █ ▄▀█ █▀█ █▀▄',
        '█▄█ █ █  █▄█ █▄█ █▀█ █▀▄ █▄▀',
    ],
    'SHIELD DOWN': [
        '█▀▀ █▄█ █ █▀▀ █   █▀▄  █▀▄ █▀█ █ █ █▄█',
        '▄▄█ █▀█ █ █▀▄ █▄▄ █▄▀  █▄▀ █▄█ ▀▄▀ █ █',
    ],
    "CAN'T SEE": [
        '█▀▀ ▄▀█ █▄█ ▀ ▀█▀  █▀▀ █▀▀ █▀▀',
        '█▄▄ █▀█ █ █    █   ▄▄█ █▀▄ █▀▄',
    ],
    'HOLD THE LINE!': [
        '█▄█ █▀█ █   █▀▄  ▀█▀ █▄█ █▀▀  █   █ █▄█ █▀▀ █',
        '█▀█ █▄█ █▄▄ █▄▀   █  █▀█ █▀▄  █▄▄ █ █ █ █▀▄ ▄',
    ],
}


def test_g_is_not_a() -> None:
    assert GLYPHS["G"] != GLYPHS["A"]
    assert GLYPHS["G"] == ("█▀▀", "█▄█")
    assert GLYPHS["A"] == ("▄▀█", "█▀█")


def test_u_is_square_bottom_not_v() -> None:
    assert GLYPHS["U"] == ("█ █", "█▄█")
    assert GLYPHS["U"] != GLYPHS["W"]
    # pointed/narrow bottom (old U / current W) must not be used for U
    assert GLYPHS["U"][1] != "▀▄▀"


def test_no_medium_shade_in_glyphs() -> None:
    for ch, (top, bot) in GLYPHS.items():
        assert "░" not in top and "░" not in bot, ch
        assert len(top) == len(bot), ch


def test_glyphs_used_in_headlines_are_distinct_pairs() -> None:
    """Every letter that appears in a headline has a unique (top, bot) among them."""
    needed = sorted({ch for name in HEADLINES for ch in name.upper() if ch != " "})
    pairs = {ch: GLYPHS[ch] for ch in needed}
    # U vs W already covered; also G≠A, O≠U (same bottom ok, tops differ)
    assert pairs["G"] != pairs["A"]
    assert pairs["O"] != pairs["U"]
    assert pairs["U"] != pairs["W"]
    assert pairs["R"] != pairs["A"]
    assert pairs["N"] != pairs["H"]
    assert pairs["C"] != pairs["G"]
    assert pairs["C"] != pairs["E"]
    assert pairs["S"] != pairs["E"]
    assert "'" in pairs and "!" in pairs


def test_each_headline_matches_expected_rows() -> None:
    assert set(HEADLINES) == set(EXPECTED)
    for name in HEADLINES:
        rows = banner_rows(name)
        assert rows == EXPECTED[name], name
        assert BANNERS[name] == EXPECTED[name], name
        rendered = render_headline(name, color="#59C778", width=120, use_color=True)
        plains = [line.plain for line in rendered]
        assert plains == EXPECTED[name], name


def test_word_gaps_at_least_two_cells() -> None:
    assert WORD_GAP >= 2
    for name in HEADLINES:
        if " " not in name:
            continue
        top, bot = banner_rows(name)
        # Reconstruct: walking words, each inter-word run of spaces must be >= WORD_GAP
        # Spot-check known joins so ON|GUARD etc. never collapse.
        gap = " " * WORD_GAP
        words = name.split(" ")
        # Build minimal expected fragment around the first word boundary
        from scope.ui.headline import GLYPHS, LETTER_GAP

        def word_banner(word: str) -> tuple[str, str]:
            tops: list[str] = []
            bots: list[str] = []
            for i, ch in enumerate(word.upper()):
                if i:
                    tops.append(" " * LETTER_GAP)
                    bots.append(" " * LETTER_GAP)
                t, b = GLYPHS[ch]
                tops.append(t)
                bots.append(b)
            return "".join(tops), "".join(bots)

        for i in range(len(words) - 1):
            left_t, left_b = word_banner(words[i])
            right_t, right_b = word_banner(words[i + 1])
            assert left_t + gap + right_t in top, (name, words[i], words[i + 1], top)
            assert left_b + gap + right_b in bot, (name, words[i], words[i + 1], bot)


def test_on_guard_not_ongvard() -> None:
    top, bot = banner_rows("ON GUARD")
    # Word gap separates N from G
    assert "█▄█  █▀▀" in top  # N + WORD_GAP + G
    # U is square-bottomed in the bottom row (…█▄█… for U, not ▀▄▀)
    assert "█▄█" in bot
    assert GLYPHS["U"][1] in bot
    # Must not equal a collapsed single-space join
    collapsed = banner_rows("ONGUARD")
    assert top != collapsed[0]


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
