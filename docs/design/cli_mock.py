#!/usr/bin/env python3
"""Throwaway Rich mock for the Scope CLI redesign (design review only).

Renders status / doctor / activity / init / error scenes to
``docs/design/cli/*.svg`` (and PNG when cairosvg is available).

  python docs/design/cli_mock.py
"""

from __future__ import annotations

import io
import sys
from dataclasses import dataclass
from pathlib import Path

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.terminal_theme import TerminalTheme
from rich.text import Text

SCOPE_THEME = TerminalTheme(
    background=(28, 28, 31),
    foreground=(235, 235, 235),
    normal=[
        (40, 40, 46),
        (235, 84, 74),
        (89, 199, 120),
        (232, 178, 51),
        (100, 140, 200),
        (160, 120, 180),
        (80, 180, 190),
        (200, 200, 205),
    ],
    bright=[
        (107, 107, 117),
        (237, 77, 69),
        (110, 220, 140),
        (242, 128, 46),
        (130, 170, 230),
        (180, 150, 210),
        (120, 210, 220),
        (245, 245, 248),
    ],
)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "cli"

# ScopeBar Theme.swift → terminal (restrained dark; meaning colors only).
BG = "rgb(28,28,31)"
FG = "rgb(235,235,235)"
FG_DIM = "rgb(158,158,168)"
FG_MUTED = "rgb(107,107,117)"
HAIRLINE = "rgb(48,48,54)"
CARD = "rgb(36,36,40)"
OK = "rgb(89,199,120)"
WARN = "rgb(230,173,51)"
DANGER = "rgb(235,84,74)"
NEUTRAL = "rgb(140,140,140)"
SEV = {
    "harmless": "rgb(158,158,158)",
    "medium": "rgb(232,178,51)",
    "high": "rgb(242,128,46)",
    "severe": "rgb(237,77,69)",
}

# PixelKnight body (16×16) from macos/ScopeBar PixelArt.swift — half-blocks, no braille.
KNIGHT_REST = [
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
SHIELD = [
    "SSSSS",
    "SsEsS",
    "SEEES",
    "SsEsS",
    ".SSS.",
    "..S..",
]


def _half(top: bool, bot: bool) -> str:
    if top and bot:
        return "█"
    if top:
        return "▀"
    if bot:
        return "▄"
    return " "


def _paint_grid(rows: list[str], palette: dict[str, str], accent: str) -> list[Text]:
    """Pair vertical pixels into half-block Text lines."""
    h = len(rows)
    w = max(len(r) for r in rows)
    lines: list[Text] = []
    for y in range(0, h, 2):
        line = Text()
        top = rows[y].ljust(w, ".")
        bot = rows[y + 1].ljust(w, ".") if y + 1 < h else "." * w
        for x in range(w):
            tc, bc = top[x], bot[x]
            top_on = tc != "."
            bot_on = bc != "."
            ch = _half(top_on, bot_on)
            if not top_on and not bot_on:
                line.append(" ")
                continue
            # Prefer top color; shield emblem uses accent.
            key = tc if top_on else bc
            color = accent if key in "PE" else palette.get(key, FG)
            if bot_on and top_on and bc in "PE" and tc not in "PE":
                color = accent
            line.append(ch, style=color)
        lines.append(line)
    return lines


FALLEN_SHIELD = [
    ".SSSSS.",
    "SsEEEsS",
]


def knight_art(accent: str, *, dim: bool = False, pose: str = "rest") -> list[Text]:
    k = 0.62 if dim else 1.0

    def c(r: float, g: float, b: float) -> str:
        return f"rgb({int(r * k * 255)},{int(g * k * 255)},{int(b * k * 255)})"

    palette = {
        "P": accent,
        "H": c(0.784, 0.804, 0.835),
        "h": c(0.549, 0.576, 0.627),
        "V": c(0.133, 0.145, 0.169),
        "B": c(0.663, 0.690, 0.733),
        "b": c(0.451, 0.478, 0.529),
        "L": c(0.427, 0.455, 0.510),
        "S": c(0.290, 0.345, 0.459),
        "s": c(0.224, 0.267, 0.361),
        "E": accent,
        "W": c(0.902, 0.914, 0.933),
        "G": c(0.690, 0.553, 0.341),
        "g": c(0.420, 0.310, 0.180),
        "Q": c(0.70, 0.72, 0.76),
        "#": accent,
    }
    grid = [list(r.ljust(16, ".")) for r in KNIGHT_REST]
    if pose == "down":
        for dy, row in enumerate(FALLEN_SHIELD):
            for dx, ch in enumerate(row):
                if ch == ".":
                    continue
                x, y = dx, 14 + dy
                if 0 <= y < 16 and 0 <= x < 16:
                    grid[y][x] = ch
    else:
        for dy, row in enumerate(SHIELD):
            for dx, ch in enumerate(row):
                if ch == ".":
                    continue
                x, y = 1 + dx, 8 + dy
                if 0 <= y < 16 and 0 <= x < 16:
                    grid[y][x] = ch
    # Reticle: four corner ticks (half-block friendly), no braille.
    frame_w, frame_h = 18, 18
    canvas = [["." for _ in range(frame_w)] for _ in range(frame_h)]
    for y in range(16):
        for x in range(16):
            canvas[y + 1][x + 1] = grid[y][x]
    for x, y in ((0, 0), (frame_w - 1, 0), (0, frame_h - 1), (frame_w - 1, frame_h - 1)):
        canvas[y][x] = "#"
    return _paint_grid(["".join(r) for r in canvas], palette, accent)


def section(label: str) -> Text:
    t = Text()
    t.append(f" {label.upper()} ", style=f"bold {FG_MUTED}")
    t.append("─" * max(8, 56 - len(label)), style=HAIRLINE)
    return t


def agent_pills(agents: list[tuple[str, str]]) -> Text:
    """(name, status) → Capsule row with status dots."""
    line = Text()
    for i, (name, status) in enumerate(agents):
        if i:
            line.append("  ")
        color = {
            "ok": OK,
            "inactive": WARN,
            "failed": DANGER,
            "missing": NEUTRAL,
        }.get(status, NEUTRAL)
        line.append("●", style=color)
        line.append(f" {name}", style=FG)
    return line


def severity_strip(counts: dict[str, int]) -> Table:
    table = Table(
        box=None,
        show_header=False,
        pad_edge=False,
        expand=True,
        padding=(0, 1),
    )
    for key in ("harmless", "medium", "high", "severe"):
        table.add_column(key, justify="left", ratio=1)
    cells = []
    for key in ("harmless", "medium", "high", "severe"):
        n = counts.get(key, 0)
        cell = Text()
        cell.append(str(n), style=f"bold {FG}")
        cell.append("\n")
        cell.append(key.capitalize(), style=SEV[key])
        cells.append(cell)
    table.add_row(*cells)
    return table


@dataclass
class EventRow:
    title: str
    severity: str
    agent: str
    when: str
    detail: str = ""
    count: int = 1


RULE_PHRASES = {
    "fs.write_outside_workspace": "write outside workspace",
    "fs.protected": "read of protected file",
    "shell.destructive": "destructive command",
    "workspace.unsafe": ": no safe workspace",
    "net.default_deny": "network access",
}


def human_title(permission: str, rule_id: str) -> str:
    verb = {"deny": "Blocked", "ask": "Flagged", "allow": "Allowed"}.get(permission, "Allowed")
    phrase = RULE_PHRASES.get(rule_id, f"by rule {rule_id}" if rule_id else "")
    if phrase.startswith(":"):
        return f"{verb}{phrase}"
    return f"{verb} {phrase}".strip()


def event_table(rows: list[EventRow]) -> Table:
    table = Table(
        box=None,
        show_header=False,
        pad_edge=False,
        expand=True,
        padding=(0, 0),
    )
    table.add_column("dot", width=2)
    table.add_column("title", ratio=3, overflow="ellipsis", no_wrap=True)
    table.add_column("agent", width=12, justify="right")
    table.add_column("when", width=8, justify="right")
    for row in rows:
        title = Text(row.title, style=FG)
        if row.count > 1:
            title.append(f"  ×{row.count}", style=FG_DIM)
        agent = Text(row.agent, style=FG_DIM)
        when = Text(row.when, style=FG_MUTED)
        table.add_row(Text("●", style=SEV[row.severity]), title, agent, when)
        if row.detail:
            table.add_row("", Text(f"  {row.detail}", style=FG_MUTED), "", "")
    return table


def cmd_text(sentence: str) -> Text:
    """Highlight `scope …` / `/hooks` chips like ScopeBar CommandText."""
    out = Text()
    tokens = [
        "scope init",
        "scope doctor",
        "scope verify",
        "scope status",
        "scope activity --min-severity medium",
        "/hooks",
    ]
    rest = sentence
    while rest:
        hit = None
        for tok in tokens:
            i = rest.find(tok)
            if i >= 0 and (hit is None or i < hit[0]):
                hit = (i, tok)
        if hit is None:
            out.append(rest, style=FG_DIM)
            break
        i, tok = hit
        if i:
            out.append(rest[:i], style=FG_DIM)
        out.append(tok, style=f"bold {FG}")
        rest = rest[i + len(tok) :]
    return out


def hero_panel(
    headline: str,
    capsule: str,
    speech: str,
    accent: str,
    *,
    dim_knight: bool = False,
    alert: bool = False,
    pose: str = "rest",
) -> Panel:
    art_lines = knight_art(accent, dim=dim_knight, pose=pose)
    left = Group(*art_lines)
    head_style = FG
    if alert or dim_knight:
        head_style = accent
    right = Group(
        Text(headline, style=f"bold {head_style}"),
        Text(),
        Text.assemble(Text("● ", style=accent), Text(capsule, style=FG)),
        Text(),
        cmd_text(speech),
    )
    grid = Table.grid(padding=(0, 2), expand=True)
    grid.add_column(width=20)
    grid.add_column(ratio=1)
    grid.add_row(left, right)
    border = accent if (alert or dim_knight) else HAIRLINE
    return Panel(
        grid,
        box=box.SQUARE,
        border_style=border,
        style=f"on {CARD}",
        padding=(1, 1),
        title=Text("SCOPE", style=f"bold {FG}"),
        title_align="left",
    )


def render_status_protected(console: Console) -> None:
    console.print(
        hero_panel(
            "ON GUARD",
            "Protected · 2 of 3 agents",
            "Turned back 4 attempts in the last 24h.",
            OK,
        )
    )
    console.print()
    console.print(section("Agents"))
    console.print(
        agent_pills(
            [
                ("Cursor", "ok"),
                ("Claude Code", "ok"),
                ("Codex", "inactive"),
            ]
        )
    )
    console.print(
        Text.assemble(
            Text("  "),
            cmd_text(
                "Codex hasn't trusted the hook. In codex, run /hooks and trust Scope guard"
            ),
        )
    )
    console.print()
    console.print(section("Severity · 24h"))
    console.print(severity_strip({"harmless": 18, "medium": 4, "high": 1, "severe": 0}))
    console.print()
    console.print(Text("1.0.0rc1 · profile balanced · ~/.scope", style=FG_MUTED))


def render_status_shield_down(console: Console) -> None:
    console.print(
        hero_panel(
            "SHIELD DOWN",
            "Exposed · 0 of 3 agents",
            "Cursor hook is inactive. Run scope init",
            DANGER,
            dim_knight=True,
            pose="down",
        )
    )
    console.print()
    console.print(section("Agents"))
    console.print(
        agent_pills(
            [
                ("Cursor", "inactive"),
                ("Claude Code", "missing"),
                ("Codex", "missing"),
            ]
        )
    )
    console.print(
        Text.assemble(Text("  "), cmd_text("Cursor hook is inactive. Run scope init"))
    )
    console.print()
    console.print(section("Severity · 24h"))
    console.print(severity_strip({"harmless": 0, "medium": 0, "high": 0, "severe": 0}))
    console.print()
    console.print(
        Text.assemble(
            Text("1.0.0rc1 · not installed · ", style=FG_MUTED),
            Text("scope init", style=f"bold {FG}"),
        )
    )


def render_doctor(console: Console) -> None:
    console.print(Text("DOCTOR", style=f"bold {FG}"))
    console.print(
        Text.assemble(
            Text("● ", style=OK),
            Text("Install healthy", style=FG),
            Text("  ·  profile balanced  ·  Cursor live", style=FG_MUTED),
        )
    )
    console.print()
    console.print(section("Agents"))
    console.print(agent_pills([("Cursor", "ok"), ("Claude Code", "missing"), ("Codex", "missing")]))
    console.print()
    console.print(section("Checks"))
    table = Table(
        box=box.SIMPLE_HEAD,
        border_style=HAIRLINE,
        show_header=True,
        header_style=FG_MUTED,
        pad_edge=False,
        expand=True,
    )
    table.add_column("Check", style=FG, no_wrap=True)
    table.add_column("State", width=10)
    table.add_column("Detail", style=FG_DIM, overflow="ellipsis")

    def state(label: str) -> Text:
        # Map coverage labels → short ScopeBar-aligned words + color
        mapping = {
            "ok": (OK, "ok"),
            "warn": (WARN, "warn"),
            "skip": (NEUTRAL, "skip"),
            "fail": (DANGER, "fail"),
        }
        color, word = mapping[label]
        return Text(word, style=f"bold {color}")

    rows = [
        ("scope_install", "ok", "profile=balanced · adapters: cursor"),
        ("cursor_hooks", "ok", "beforeShellExecution, beforeReadFile, beforeMCPExecution"),
        ("cursor_guard", "ok", "guard matches package source"),
        ("hook_live", "ok", "permission=allow"),
        ("hook_interpreter", "ok", "durable python via run_cursor_guard"),
        ("runtime_source", "ok", "stamp matches CLI"),
        ("os_sandbox", "ok", "landlock ABI 4"),
        ("last_verify", "warn", "no last_verify.json — run scope verify"),
        ("shell_wrap", "skip", "opt-in off (D017)"),
        ("claude_hooks", "skip", "not installed"),
        ("codex_config", "skip", "not installed"),
    ]
    for name, st, detail in rows:
        table.add_row(Text(name), state(st), Text(detail, style=FG_DIM))
    console.print(table)
    console.print()
    console.print(
        Text("Labels: ok = healthy · warn = action useful · skip = not in play · fail = broken", style=FG_MUTED)
    )


def render_activity(console: Console) -> None:
    console.print(section("Watch log · 24h"))
    rows = [
        EventRow(
            human_title("deny", "fs.write_outside_workspace"),
            "medium",
            "Cursor",
            "2m ago",
            "~/Documents/notes.txt",
            count=3,
        ),
        EventRow(
            human_title("deny", "shell.destructive"),
            "high",
            "Cursor",
            "18m ago",
            "rm -rf /tmp/build",
            count=1,
        ),
        EventRow(
            human_title("deny", "fs.protected"),
            "severe",
            "Claude Code",
            "1h ago",
            "~/.ssh/id_ed25519",
            count=1,
        ),
        EventRow(
            human_title("allow", "fs.protected"),
            "harmless",
            "Cursor",
            "3h ago",
            "package.json",
            count=12,
        ),
        EventRow("Scope profile applied", "harmless", "Cursor", "1d ago", "balanced", 1),
    ]
    console.print(event_table(rows))
    console.print()
    console.print(
        Text.assemble(
            Text("5 rows", style=FG_MUTED),
            Text("  ·  ", style=HAIRLINE),
            Text("collapsed repeats", style=FG_MUTED),
            Text("  ·  ", style=HAIRLINE),
            Text("15 raw events", style=FG_MUTED),
        )
    )


def render_init_success(console: Console) -> None:
    console.print(
        hero_panel(
            "ON GUARD",
            "Protected · 1 of 3 agents",
            "Hooks installed. All quiet on the wall.",
            OK,
        )
    )
    console.print()
    console.print(section("Installed"))
    table = Table(box=None, show_header=False, pad_edge=False, padding=(0, 1))
    table.add_column("k", style=FG_MUTED, width=14)
    table.add_column("v", style=FG)
    table.add_row("adapter", "Cursor")
    table.add_row("profile", "balanced")
    table.add_row("backup", "20261202T144219Z")
    table.add_row("hooks", "~/.cursor/hooks.json")
    console.print(table)
    console.print()
    console.print(section("Next"))
    console.print(Text("  scope status", style=FG))
    console.print(Text("  scope verify", style=FG))
    console.print(Text("  scope activity --min-severity medium", style=FG))


def render_error(console: Console) -> None:
    body = Text()
    body.append("No such command ", style=FG)
    body.append("nosuch", style=f"bold {DANGER}")
    body.append(".\n\n", style=FG)
    body.append("Try ", style=FG_DIM)
    body.append("scope --help", style=FG)
    body.append(" for commands.", style=FG_DIM)
    console.print(
        Panel(
            body,
            title=Text("ERROR", style=f"bold {DANGER}"),
            title_align="left",
            border_style=DANGER,
            box=box.SQUARE,
            style=f"on {CARD}",
            padding=(1, 2),
        )
    )


SCENES = {
    "status_protected": render_status_protected,
    "status_shield_down": render_status_shield_down,
    "doctor": render_doctor,
    "activity": render_activity,
    "init_success": render_init_success,
    "error": render_error,
}


def make_console(*, record: bool, width: int = 88, quiet: bool = False) -> Console:
    return Console(
        record=record,
        width=width,
        force_terminal=True,
        color_system="truecolor",
        soft_wrap=False,
        emoji=False,
        file=io.StringIO() if quiet else None,
    )


def export_svg(name: str, render_fn) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    console = make_console(record=True, quiet=True)
    render_fn(console)
    path = OUT / f"{name}.svg"
    console.save_svg(str(path), title=f"scope · {name}", theme=SCOPE_THEME)
    return path


def maybe_png(svg_path: Path) -> Path | None:
    try:
        import cairosvg
    except ImportError:
        return None
    png = svg_path.with_suffix(".png")
    cairosvg.svg2png(url=str(svg_path), write_to=str(png), background_color="#1c1c1f")
    return png


def main() -> int:
    written: list[Path] = []
    preview = "--preview" in sys.argv
    for name, fn in SCENES.items():
        svg = export_svg(name, fn)
        written.append(svg)
        png = maybe_png(svg)
        if png:
            written.append(png)
        if preview:
            print(f"=== {name} ===", file=sys.stderr)
            c = make_console(record=False)
            fn(c)
            print(file=sys.stderr)
    print("Wrote:", file=sys.stderr)
    for p in written:
        print(f"  {p.relative_to(ROOT.parent.parent)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
