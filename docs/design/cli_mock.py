#!/usr/bin/env python3
"""Throwaway Rich mock for the Scope CLI redesign (design review only).

Renders scenes to docs/design/cli/*.svg and rasterizes each to PNG at 2×
via headless Chromium (playwright). Knight pixels use ▀ with BOTH
Style(color=…) and bgcolor so Chromium SVG text/background nodes stay visible.

  python docs/design/cli_mock.py
  python docs/design/cli_mock.py --preview
"""

from __future__ import annotations

import io
import sys
from dataclasses import dataclass
from pathlib import Path

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.style import Style
from rich.table import Table
from rich.terminal_theme import TerminalTheme
from rich.text import Text

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "cli"

# Exact ScopeBar Theme.swift floats → hex
BG = "#1C1C1F"
CARD = "#252528"
HAIR = "#2A2A2E"
FG = "#EBEBEB"
FG2 = "#9E9E9E"
FG3 = "#6B6B6B"
OK = "#59C778"
WARN = "#E6AD33"
DANGER = "#EB544A"
NEUTRAL = "#8C8C8C"
SEV = {
    "harmless": "#9E9E9E",
    "medium": "#E8B233",
    "high": "#F2802E",
    "severe": "#ED4D45",
}

SCOPE_THEME = TerminalTheme(
    background=(0x1C, 0x1C, 0x1F),
    foreground=(0xEB, 0xEB, 0xEB),
    normal=[
        (0x2A, 0x2A, 0x2E),
        (0xEB, 0x54, 0x4A),
        (0x59, 0xC7, 0x78),
        (0xE8, 0xB2, 0x33),
        (0x64, 0x8C, 0xC8),
        (0xA0, 0x78, 0xB4),
        (0x50, 0xB4, 0xBE),
        (0xC8, 0xC8, 0xCD),
    ],
    bright=[
        (0x6B, 0x6B, 0x6B),
        (0xED, 0x4D, 0x45),
        (0x6E, 0xDC, 0x8C),
        (0xF2, 0x80, 0x2E),
        (0x82, 0xAA, 0xE6),
        (0xB4, 0x96, 0xD2),
        (0x78, 0xD2, 0xDC),
        (0xF5, 0xF5, 0xF8),
    ],
)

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


def _dim_hex(hex_color: str, k: float = 0.62) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"#{int(r * k):02X}{int(g * k):02X}{int(b * k):02X}"


def knight_palette(accent: str, dim: bool) -> dict[str, str]:
    def c(r: float, g: float, b: float) -> str:
        k = 0.62 if dim else 1.0
        return f"#{int(r * k * 255):02X}{int(g * k * 255):02X}{int(b * k * 255):02X}"

    acc = _dim_hex(accent) if dim else accent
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
        "W": c(0.902, 0.914, 0.933),
        "G": c(0.690, 0.553, 0.341),
        "g": c(0.420, 0.310, 0.180),
        "Q": c(0.70, 0.72, 0.76),
        "#": acc,
        "+": HAIR,
    }


def compose_knight(pose: str = "rest") -> list[str]:
    grid = [list(r.ljust(16, ".")) for r in BODY]
    if pose == "down":
        for dy, row in enumerate(FALLEN):
            for dx, ch in enumerate(row):
                if ch != "." and 0 <= 14 + dy < 16 and 0 <= dx < 16:
                    grid[14 + dy][dx] = ch
    else:
        for dy, row in enumerate(SHIELD):
            for dx, ch in enumerate(row):
                if ch != ".":
                    grid[8 + dy][1 + dx] = ch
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


def render_knight(accent: str, *, dim: bool = False, pose: str = "rest") -> list[Text]:
    """Every cell is ▀ with BOTH color and bgcolor — required for Chromium SVG."""
    rows = compose_knight(pose)
    pal = knight_palette(accent, dim)
    lines: list[Text] = []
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


def section(label: str, width: int = 96) -> Text:
    t = Text()
    t.append(f" {label.upper()} ", style=Style(bold=True, color=FG3))
    t.append("─" * max(4, width - len(label) - 3), style=Style(color=HAIR))
    return t


def cmd_chip(sentence: str) -> Text:
    tokens = [
        "scope activity --min-severity medium",
        "scope watch",
        "scope status",
        "scope doctor",
        "scope verify",
        "scope init",
        "/hooks",
    ]
    out = Text()
    rest = sentence
    while rest:
        hit = None
        for tok in tokens:
            i = rest.find(tok)
            if i >= 0 and (hit is None or i < hit[0]):
                hit = (i, tok)
        if hit is None:
            out.append(rest, style=Style(color=FG2))
            break
        i, tok = hit
        if i:
            out.append(rest[:i], style=Style(color=FG2))
        out.append(tok, style=Style(bold=True, color=FG))
        rest = rest[i + len(tok) :]
    return out


def status_pill(text: str, accent: str) -> Text:
    t = Text()
    t.append(" ", style=Style(bgcolor=HAIR))
    t.append("●", style=Style(color=accent, bgcolor=HAIR))
    t.append(f" {text} ", style=Style(color=FG, bgcolor=HAIR))
    return t


def agent_pills(agents: list[tuple[str, str]]) -> Text:
    colors = {"ok": OK, "inactive": WARN, "failed": DANGER, "missing": NEUTRAL}
    line = Text()
    for i, (name, status) in enumerate(agents):
        if i:
            line.append("  ")
        c = colors.get(status, NEUTRAL)
        line.append(" ", style=Style(bgcolor=CARD))
        line.append("●", style=Style(color=c, bgcolor=CARD))
        line.append(f" {name} ", style=Style(color=FG, bgcolor=CARD))
    return line


def severity_tiles(counts: dict[str, int], *, compact: bool = False) -> Table:
    table = Table(
        box=box.SQUARE,
        border_style=Style(color=HAIR),
        show_header=False,
        pad_edge=False,
        expand=True,
        padding=(0, 1),
    )
    keys = ("harmless", "medium", "high", "severe")
    for k in keys:
        table.add_column(k, ratio=1, justify="left")
    cells = []
    bar_w = 8 if compact else 12
    for k in keys:
        color = SEV[k]
        cell = Text()
        cell.append(" " * bar_w + "\n", style=Style(bgcolor=color))
        cell.append(f"{counts.get(k, 0)}\n", style=Style(bold=True, color=FG))
        cell.append(k.capitalize(), style=Style(color=color))
        cells.append(cell)
    table.add_row(*cells)
    return table


def badge(sev: str) -> Text:
    label = {"harmless": "HARMLESS", "medium": "MEDIUM", "high": "HIGH", "severe": "SEVERE"}[sev]
    return Text(f" {label} ", style=Style(bold=True, color=SEV[sev], bgcolor=CARD))


@dataclass
class EventRow:
    title: str
    severity: str
    agent: str
    when: str
    detail: str = ""
    count: int = 1


def event_block(rows: list[EventRow]) -> Table:
    table = Table(box=None, show_header=False, pad_edge=False, expand=True, padding=(0, 0))
    table.add_column("title", ratio=4, no_wrap=True, overflow="ellipsis")
    table.add_column("meta", width=22, justify="right", no_wrap=True)
    table.add_column("badge", width=12, justify="right", no_wrap=True)
    for row in rows:
        title = Text()
        title.append("● ", style=Style(color=SEV[row.severity]))
        title.append(row.title, style=Style(bold=True, color=FG))
        if row.count > 1:
            title.append(f"  ×{row.count}", style=Style(color=FG2))
        meta = Text(f"{row.agent} · {row.when}", style=Style(color=FG3))
        table.add_row(title, meta, badge(row.severity))
        if row.detail:
            dim = Text("  " + row.detail, style=Style(color=FG3))
            table.add_row(dim, Text(""), Text(""))
    return table


def hero(
    headline: str,
    pill: str,
    speech: str,
    accent: str,
    *,
    dim: bool = False,
    pose: str = "rest",
    width: int = 100,
) -> Panel:
    art = Group(*render_knight(accent, dim=dim, pose=pose))
    right = Group(
        Text(headline, style=Style(bold=True, color=accent if dim else FG)),
        Text(""),
        status_pill(pill, accent),
        Text(""),
        cmd_chip(speech),
    )
    grid = Table.grid(padding=(0, 3), expand=True)
    grid.add_column(width=22)
    grid.add_column(ratio=1)
    grid.add_row(art, right)
    return Panel(
        grid,
        box=box.SQUARE,
        border_style=Style(color=accent if dim else HAIR),
        style=Style(bgcolor=CARD),
        padding=(1, 1),
        title=Text(" SCOPE ", style=Style(bold=True, color=FG, bgcolor=CARD)),
        title_align="left",
        width=min(width, 100),
    )


LAST_EVENTS = [
    EventRow("Blocked write outside workspace", "medium", "Cursor", "2m ago", "~/Documents/notes.txt", 3),
    EventRow("Blocked destructive command", "severe", "Cursor", "18m ago", "rm -rf /tmp/build"),
    EventRow("Blocked read of protected file", "high", "Claude Code", "1h ago", "~/.ssh/id_ed25519"),
]


def render_status_protected(console: Console, *, width: int = 100) -> None:
    compact = width < 90
    console.print(
        hero(
            "ON GUARD",
            "Protected · 3 of 3 agents",
            "Turned back 4 attempts in the last 24h.",
            OK,
            width=width,
        )
    )
    console.print()
    console.print(section("Severity · 24h", width))
    console.print(severity_tiles({"harmless": 18, "medium": 4, "high": 1, "severe": 0}, compact=compact))
    console.print()
    console.print(section("Agents", width))
    console.print(agent_pills([("Cursor", "ok"), ("Claude Code", "ok"), ("Codex", "ok")]))
    console.print()
    console.print(section("Watch · last 3", width))
    console.print(event_block(LAST_EVENTS))
    console.print()
    console.print(Text("1.0.0rc1 · profile balanced · ~/.scope", style=Style(color=FG3)))


def render_status_shield_down(console: Console, *, width: int = 100) -> None:
    console.print(
        hero(
            "SHIELD DOWN",
            "Exposed · 0 of 3 agents",
            "Cursor hook is inactive. Run scope init",
            DANGER,
            dim=True,
            pose="down",
            width=width,
        )
    )
    console.print()
    console.print(section("Severity · 24h", width))
    console.print(severity_tiles({"harmless": 0, "medium": 0, "high": 0, "severe": 0}, compact=width < 90))
    console.print()
    console.print(section("Agents", width))
    console.print(
        agent_pills([("Cursor", "inactive"), ("Claude Code", "missing"), ("Codex", "missing")])
    )
    console.print(Text.assemble(Text("  "), cmd_chip("Cursor hook is inactive. Run scope init")))
    console.print()
    console.print(section("Watch · last 3", width))
    console.print(Text("  Nothing in the last 24 hours.", style=Style(color=FG3)))
    console.print()
    console.print(
        Text.assemble(
            Text("1.0.0rc1 · not installed · ", style=Style(color=FG3)),
            Text("scope init", style=Style(bold=True, color=FG)),
        )
    )


def render_doctor(console: Console, *, width: int = 100) -> None:
    console.print(Text("DOCTOR", style=Style(bold=True, color=FG)))
    console.print(
        Text.assemble(
            Text("● ", style=Style(color=OK)),
            Text("Install healthy", style=Style(bold=True, color=FG)),
            Text("  ·  profile balanced  ·  Cursor live", style=Style(color=FG2)),
        )
    )
    console.print()
    console.print(section("Agents", width))
    console.print(
        agent_pills([("Cursor", "ok"), ("Claude Code", "ok"), ("Codex", "inactive")])
    )
    console.print(
        Text.assemble(
            Text("  "),
            cmd_chip("Codex hasn't trusted the hook. In codex, run /hooks and trust Scope guard"),
        )
    )
    console.print()
    console.print(section("Protection", width))
    prot = Table(box=None, show_header=False, pad_edge=False, expand=True, padding=(0, 1))
    prot.add_column("state", width=6)
    prot.add_column("what", ratio=2)
    prot.add_column("fix", ratio=2)

    def prow(ok: bool, what: str, fix: str = "") -> None:
        st = (
            Text(" ok ", style=Style(bold=True, color=OK, bgcolor=CARD))
            if ok
            else Text("warn", style=Style(bold=True, color=WARN, bgcolor=CARD))
        )
        prot.add_row(st, Text(what, style=Style(color=FG)), cmd_chip(fix) if fix else Text(""))

    prow(True, "Cursor hooks present (shell, read, MCP)")
    prow(True, "Claude Code PreToolUse hook live")
    prow(False, "OS sandbox not verified this session", "Run scope verify")
    prow(True, "Hardlink preflight clean")
    console.print(prot)
    console.print()
    console.print(section("Runtime", width))
    run = Table(box=None, show_header=False, pad_edge=False, expand=True, padding=(0, 1))
    run.add_column("state", width=6)
    run.add_column("what", ratio=2)
    run.add_column("fix", ratio=2)
    run.add_row(
        Text(" ok ", style=Style(bold=True, color=OK, bgcolor=CARD)),
        Text("CLI and hook runtime match (1.0.0rc1)", style=Style(color=FG)),
        Text(""),
    )
    run.add_row(
        Text(" ok ", style=Style(bold=True, color=OK, bgcolor=CARD)),
        Text("Live hook probe returned allow", style=Style(color=FG)),
        Text(""),
    )
    run.add_row(
        Text("skip", style=Style(bold=True, color=NEUTRAL, bgcolor=CARD)),
        Text("Shell wrap via scope run is off", style=Style(color=FG2)),
        Text("opt-in at setup", style=Style(color=FG3)),
    )
    console.print(run)
    console.print()
    console.print(Text("Tip: scope doctor --verbose for raw check ids.", style=Style(color=FG3)))


def render_activity(console: Console, *, width: int = 100) -> None:
    console.print(section("Watch log", width))
    console.print(Text(" TODAY ", style=Style(bold=True, color=FG3, bgcolor=HAIR)))
    today = [
        EventRow("Blocked write outside workspace", "medium", "Cursor", "2m ago", "~/Documents/notes.txt", 3),
        EventRow("Blocked destructive command", "severe", "Cursor", "18m ago", "rm -rf /tmp/build"),
        EventRow("Blocked read of protected file", "high", "Claude Code", "1h ago", "~/.ssh/id_ed25519"),
        EventRow("Allowed read of protected file", "harmless", "Cursor", "3h ago", "package.json", 12),
    ]
    console.print(event_block(today))
    console.print()
    console.print(Text(" YESTERDAY ", style=Style(bold=True, color=FG3, bgcolor=HAIR)))
    yday = [
        EventRow("Scope profile applied", "harmless", "Cursor", "1d ago", "balanced"),
        EventRow("Blocked network access", "medium", "Codex", "1d ago", "api.example.com:443"),
    ]
    console.print(event_block(yday))
    console.print()
    console.print(
        Text.assemble(
            Text("6 rows · collapsed repeats · 18 raw  ·  ", style=Style(color=FG3)),
            Text("filters: ", style=Style(color=FG3)),
            Text("--min-severity", style=Style(color=FG2)),
            Text("  ", style=Style(color=FG3)),
            Text("--adapter", style=Style(color=FG2)),
            Text("  ", style=Style(color=FG3)),
            Text("--since", style=Style(color=FG2)),
        )
    )


def render_init_success(console: Console, *, width: int = 100) -> None:
    console.print(
        hero(
            "ON GUARD",
            "Protected · 3 of 3 agents",
            "Hooks installed. All quiet on the wall.",
            OK,
            width=width,
        )
    )
    console.print()
    console.print(section("Installed", width))
    check = Table(box=None, show_header=False, pad_edge=False, padding=(0, 1))
    check.add_column("mark", width=3)
    check.add_column("agent", width=14)
    check.add_column("detail", ratio=1)
    for agent, detail in (
        ("Cursor", "hooks.json + sandbox.json · balanced"),
        ("Claude Code", "PreToolUse hook · balanced"),
        ("Codex", "hooks.json trusted · balanced"),
    ):
        check.add_row(
            Text("✓", style=Style(bold=True, color=OK)),
            Text(agent, style=Style(bold=True, color=FG)),
            Text(detail, style=Style(color=FG2)),
        )
    console.print(check)
    console.print()
    console.print(section("Next", width))
    console.print(Text("  scope status", style=Style(bold=True, color=FG)))
    console.print(Text("  scope watch", style=Style(bold=True, color=FG)))


def render_error(console: Console, *, width: int = 100) -> None:
    console.print(Text("ERROR  No such command 'nosuch'", style=Style(bold=True, color=DANGER)))
    console.print(Text("Scope doesn't know that command.", style=Style(color=FG2)))
    console.print(
        Text.assemble(
            Text("Fix: ", style=Style(color=FG3)),
            Text("scope --help", style=Style(bold=True, color=FG)),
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


def make_console(*, record: bool, width: int = 100, quiet: bool = False) -> Console:
    return Console(
        record=record,
        width=width,
        force_terminal=True,
        color_system="truecolor",
        soft_wrap=False,
        emoji=False,
        file=io.StringIO() if quiet else None,
    )


def export_svg(name: str, render_fn, *, width: int = 100) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    console = make_console(record=True, quiet=True, width=width)
    render_fn(console, width=width)
    path = OUT / f"{name}.svg"
    console.save_svg(str(path), title=f"scope · {name}", theme=SCOPE_THEME)
    return path


def rasterize_playwright(svg_path: Path, scale: float = 2.0) -> Path:
    from playwright.sync_api import sync_playwright

    png_path = svg_path.with_suffix(".png")
    uri = svg_path.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(device_scale_factor=scale, viewport={"width": 1200, "height": 1000})
        page.goto(uri, wait_until="networkidle")
        box = page.evaluate(
            """() => {
              const s = document.querySelector('svg');
              if (!s) return null;
              const r = s.getBoundingClientRect();
              return {w: Math.ceil(r.width), h: Math.ceil(r.height)};
            }"""
        )
        if box and box["w"] > 0 and box["h"] > 0:
            page.set_viewport_size({"width": int(box["w"]) + 24, "height": int(box["h"]) + 24})
            page.goto(uri, wait_until="networkidle")
        page.locator("svg").first.screenshot(path=str(png_path), type="png")
        n_text = page.evaluate("() => document.querySelectorAll('text').length")
        n_rect = page.evaluate("() => document.querySelectorAll('rect').length")
        browser.close()
    needs_knight = any(k in svg_path.stem for k in ("status_", "init_success"))
    if needs_knight and n_text < 80:
        raise RuntimeError(f"{svg_path.name}: only {n_text} <text> — knight likely missing")
    if needs_knight and n_rect < 40:
        raise RuntimeError(f"{svg_path.name}: only {n_rect} <rect> — bgcolor cells missing")
    if n_text < 3:
        raise RuntimeError(f"{svg_path.name}: nearly empty ({n_text} text nodes)")
    min_bytes = 2000 if svg_path.stem == "error" else 8000
    if png_path.stat().st_size < min_bytes:
        raise RuntimeError(f"{png_path.name}: too small ({png_path.stat().st_size} B)")
    return png_path


def main() -> int:
    assert "Style(color=tc, bgcolor=bc)" in Path(__file__).read_text(encoding="utf-8")
    preview = "--preview" in sys.argv
    width = 100
    written: list[Path] = []
    for name, fn in SCENES.items():
        svg = export_svg(name, fn, width=width)
        written.append(svg)
        written.append(rasterize_playwright(svg, scale=2.0))
        if preview:
            print(f"=== {name} ===", file=sys.stderr)
            c = make_console(record=False, width=width)
            fn(c, width=width)
            print(file=sys.stderr)
    for name, fn in (
        ("status_protected_80", render_status_protected),
        ("status_shield_down_80", render_status_shield_down),
    ):
        svg = export_svg(name, fn, width=80)
        written.append(svg)
        written.append(rasterize_playwright(svg, scale=2.0))
    print("Wrote:", file=sys.stderr)
    for p in written:
        print(f"  {p.relative_to(ROOT.parent.parent)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
