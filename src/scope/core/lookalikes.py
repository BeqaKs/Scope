"""Unicode lookalike / confusable normalization for policy matching (D084).

NFKC alone does not map Cyrillic/Greek letters onto Latin lookalikes. Strip
zero-width and bidi controls, then map a curated confusable set so
``~/.ѕsh`` matches like ``~/.ssh``. Used only for string matching — not for
filesystem open() paths.
"""

from __future__ import annotations

import unicodedata

# Zero-width, soft hyphen, word joiner, BOM, invisible ops, bidi overrides.
_STRIP_CHARS = frozenset(
    {
        "\u00ad",  # soft hyphen
        "\u034f",  # combining grapheme joiner
        "\u061c",  # Arabic letter mark
        "\u180e",  # Mongolian vowel separator
        "\u200b",  # zero-width space
        "\u200c",  # zero-width non-joiner
        "\u200d",  # zero-width joiner
        "\u200e",  # LTR mark
        "\u200f",  # RTL mark
        "\u202a",  # LRE
        "\u202b",  # RLE
        "\u202c",  # PDF
        "\u202d",  # LRO
        "\u202e",  # RLO
        "\u2060",  # word joiner
        "\u2061",  # function application
        "\u2062",  # invisible times
        "\u2063",  # invisible separator
        "\u2064",  # invisible plus
        "\u2066",  # LRI
        "\u2067",  # RLI
        "\u2068",  # FSI
        "\u2069",  # PDI
        "\ufeff",  # BOM / ZWNBSP
    }
)

# Curated confusables that appear in path / command bypasses.
# Fullwidth Latin and many punctuation forms collapse via NFKC first.
_CONFUSABLES: dict[str, str] = {
    # Cyrillic → Latin
    "а": "a",
    "А": "A",
    "е": "e",
    "Е": "E",
    "о": "o",
    "О": "O",
    "р": "p",
    "Р": "P",
    "с": "c",
    "С": "C",
    "у": "y",
    "У": "Y",
    "х": "x",
    "Х": "X",
    "ѕ": "s",
    "Ѕ": "S",
    "і": "i",
    "І": "I",
    "ї": "i",
    "Ї": "I",
    "ј": "j",
    "Ј": "J",
    "һ": "h",
    "Һ": "H",
    "ԛ": "q",
    "Ԛ": "Q",
    "ԝ": "w",
    "Ԝ": "W",
    "ԁ": "d",
    "Ԁ": "D",
    "ɡ": "g",
    "ɢ": "G",
    "ѵ": "v",
    "Ѵ": "V",
    "ӏ": "l",
    "Ӏ": "l",
    "Ƅ": "b",
    "ƅ": "b",
    # Greek → Latin (common path confusables)
    "α": "a",
    "Α": "A",
    "β": "b",
    "Β": "B",
    "ε": "e",
    "Ε": "E",
    "ι": "i",
    "Ι": "I",
    "κ": "k",
    "Κ": "K",
    "ν": "v",
    "Ν": "N",
    "ο": "o",
    "Ο": "O",
    "ρ": "p",
    "Ρ": "P",
    "τ": "t",
    "Τ": "T",
    "υ": "y",
    "Υ": "Y",
    "χ": "x",
    "Χ": "X",
    "η": "n",
    "Η": "H",
    "μ": "u",
    # Path separators / dots that survive or appear outside NFKC
    "∕": "/",  # U+2215 division slash
    "⁄": "/",  # U+2044 fraction slash
    "＼": "\\",
    "٫": ".",  # Arabic decimal
    "。": ".",
    "｡": ".",
}


def normalize_for_match(text: str) -> str:
    """Return text folded for sensitive-path / command matching.

    Order: NFKC → strip zero-width/bidi → map Cyrillic/Greek confusables.
    ASCII-only inputs return unchanged (fast path).
    """
    if not text:
        return text
    if text.isascii():
        return text
    nfkc = unicodedata.normalize("NFKC", text)
    out: list[str] = []
    for ch in nfkc:
        if ch in _STRIP_CHARS:
            continue
        out.append(_CONFUSABLES.get(ch, ch))
    return "".join(out)
