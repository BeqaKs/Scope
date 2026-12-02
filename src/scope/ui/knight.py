"""Half-block pixel knight (ScopeBar PixelArt) — ▀ with color+bgcolor."""

from __future__ import annotations

from rich.style import Style
from rich.text import Text

from scope.ui.theme import BG, HAIR, OK

BODY = [
    "................",
    ".......PP.......",
    "......PP........",
    ".....HHHHH......",
    "....HHHHHHH.....",
    "....HHVVVVH.....",
    "....HHHHHHH.....",
    ".....hhhhh......",
    "....BBBBBBBB....",
    "...BBBBBBBBBB...",
    "...BBbBBBBbBB...",
    "....BBBBBBBB....",
    "....bbbbbbbb....",
    ".....LL..LL.....",
    ".....LL..LL.....",
    "....LLL..LLL....",
]
SHIELD = ["SSSSS", "SsEsS", "SEEES", "SsEsS", ".SSS.", "..S.."]
FALLEN = [".SSSSS.", "SsEEEsS"]
QUESTION = [".QQ.", "Q..Q", "...Q", "..Q.", "....", "..Q."]

KNIGHT_MIN_WIDTH = 72


def _dim(hex_color: str, k: float = 0.62) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"#{int(r * k):02X}{int(g * k):02X}{int(b * k):02X}"


def _palette(accent: str, dim: bool) -> dict[str, str]:
    def c(r: float, g: float, b: float) -> str:
        k = 0.62 if dim else 1.0
        return f"#{int(r * k * 255):02X}{int(g * k * 255):02X}{int(b * k * 255):02X}"

    acc = _dim(accent) if dim else accent
    return {
        ".": BG,
        "P": acc,
        "E": acc,
        "H": c(0.784, 0.804, 0.835),
        "h": c(0.549, 0.576, 0.627),
        "V": c(0.133, 0.145, 0.169),
        "B": c(0.663, 0.690, 0.733),
        "b": c(0.451, 0.478, 0.529),
        "L": c(0.427, 0.455, 0.510),
        "S": c(0.290, 0.345, 0.459),
        "s": c(0.224, 0.267, 0.361),
        "Q": c(0.70, 0.72, 0.76),
        "#": acc,
        "+": HAIR,
    }


def compose(pose: str = "rest") -> list[str]:
    grid = [list(r.ljust(16, ".")) for r in BODY]
    if pose == "down":
        for dy, row in enumerate(FALLEN):
            for dx, ch in enumerate(row):
                if ch != "." and 0 <= 14 + dy < 16 and 0 <= dx < 16:
                    grid[14 + dy][dx] = ch
    elif pose == "unsure":
        for dy, row in enumerate(QUESTION):
            for dx, ch in enumerate(row):
                if ch != ".":
                    grid[dy][12 + dx] = ch
        for dy, row in enumerate(SHIELD):
            for dx, ch in enumerate(row):
                if ch != ".":
                    grid[8 + dy][1 + dx] = ch
    else:  # rest / shield_up
        sy = 4 if pose == "shield_up" else 8
        sx = 2 if pose == "shield_up" else 1
        for dy, row in enumerate(SHIELD):
            for dx, ch in enumerate(row):
                if ch != ".":
                    grid[sy + dy][sx + dx] = ch
    fw = 20
    canvas = [["." for _ in range(fw)] for _ in range(fw)]
    for y in range(16):
        for x in range(16):
            canvas[y + 2][x + 2] = grid[y][x]
    for x, y in ((1, 1), (fw - 2, 1), (1, fw - 2), (fw - 2, fw - 2)):
        canvas[y][x] = "#"
        canvas[y][x + (1 if x == 1 else -1)] = "#"
        canvas[y + (1 if y == 1 else -1)][x] = "#"
    mid = fw // 2
    for x, y in ((mid, 0), (mid, fw - 1), (0, mid), (fw - 1, mid)):
        canvas[y][x] = "+"
    return ["".join(r) for r in canvas]


def render_knight(
    accent: str = OK,
    *,
    dim: bool = False,
    pose: str = "rest",
    color: bool = True,
) -> list[Text]:
    rows = compose(pose)
    if not color:
        # Plain ASCII outline — no half-block color cells.
        lines: list[Text] = []
        for y in range(0, len(rows), 2):
            top, bot = rows[y], rows[y + 1] if y + 1 < len(rows) else "." * len(rows[y])
            buf = []
            for x in range(len(top)):
                on = top[x] != "." or bot[x] != "."
                buf.append("#" if on else " ")
            lines.append(Text("".join(buf)))
        return lines
    pal = _palette(accent, dim)
    lines = []
    for y in range(0, len(rows), 2):
        top = rows[y]
        bot = rows[y + 1] if y + 1 < len(rows) else "." * len(top)
        line = Text()
        for x in range(len(top)):
            tc = pal.get(top[x], BG)
            bc = pal.get(bot[x], BG)
            line.append("▀", style=Style(color=tc, bgcolor=bc))
        lines.append(line)
    return lines
