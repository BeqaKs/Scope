#!/usr/bin/env python3
"""Export install-wizard terminal renders to docs/design/cli/real/.

Uses live ``scope.ui.render_wizard`` against a throwaway plan (no disk writes
beyond SVG/PNG under docs/design/cli/real/). Fake HOME only for path strings.

  PYTHONPATH=src python docs/design/export_wizard_renders.py
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
from pathlib import Path

from rich.console import Console
from rich.terminal_theme import TerminalTheme

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "cli" / "real"
sys.path.insert(0, str(ROOT / "src"))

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


def make_console(*, width: int) -> Console:
    return Console(
        record=True,
        width=width,
        force_terminal=True,
        color_system="truecolor",
        soft_wrap=False,
        emoji=False,
        file=io.StringIO(),
    )


def export_svg(name: str, render_fn, *, width: int) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    console = make_console(width=width)
    render_fn(console, width=width)
    path = OUT / f"{name}.svg"
    console.save_svg(str(path), title=f"scope · {name}", theme=SCOPE_THEME)
    return path


def rasterize_playwright(svg_path: Path, scale: float = 2.0) -> Path | None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(f"skip PNG (no playwright): {svg_path.name}", file=sys.stderr)
        return None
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
        browser.close()
    return png_path


def main() -> int:
    from scope.adapters.base import AdapterId, ApplyResult
    from scope.cli.wizard import EnvCheck, WizardPlan, collect_env_checks
    from scope.config.paths import scope_paths
    from scope.config.profiles import ProfileName
    from scope.ui.render_wizard import (
        render_wizard_review,
        render_wizard_summary,
        render_wizard_welcome,
    )

    # Isolate HOME for path strings in env checks — never the developer's real home.
    with tempfile.TemporaryDirectory(prefix="scope-wizard-render-") as tmp:
        home = Path(tmp) / "home"
        home.mkdir()
        os.environ["HOME"] = str(home)
        os.environ.pop("SCOPE_HOME", None)
        paths = scope_paths()
        paths.ensure()
        checks = collect_env_checks(paths)
        # Stable fixture lines for screenshots (avoid host-specific noise).
        checks = [
            EnvCheck("Python", True, "3.12.0"),
            EnvCheck("Platform", True, "Darwin arm64"),
            EnvCheck("Home", True, f"writable ({home})"),
            EnvCheck("Terminal", True, "interactive TTY"),
        ]
        plan = WizardPlan(
            adapters=[AdapterId.CURSOR, AdapterId.CLAUDE_CODE, AdapterId.CODEX],
            profile=ProfileName.BALANCED,
            trust_codex=True,
            launch_bar=True,
            login_bar=True,
            no_bar=False,
            env_checks=checks,
        )
        results = [
            ApplyResult(
                adapter=AdapterId.CURSOR,
                profile=ProfileName.BALANCED,
                backup_id="20261211T120000Z",
                wrote=[str(home / ".cursor" / "hooks.json")],
            ),
            ApplyResult(
                adapter=AdapterId.CLAUDE_CODE,
                profile=ProfileName.BALANCED,
                backup_id="20261211T120000Z",
                wrote=[str(home / ".claude" / "settings.json")],
            ),
            ApplyResult(
                adapter=AdapterId.CODEX,
                profile=ProfileName.BALANCED,
                backup_id="20261211T120000Z",
                wrote=[str(home / ".codex" / "hooks.json")],
            ),
        ]

        scenes = {
            "wizard_welcome": lambda c, width: render_wizard_welcome(
                checks, console=c, width=width
            ),
            "wizard_review": lambda c, width: render_wizard_review(
                plan, console=c, width=width
            ),
            "wizard_summary": lambda c, width: render_wizard_summary(
                plan,
                results,
                codex_trusted=True,
                verify_ok=True,
                console=c,
                width=width,
            ),
        }

        written: list[Path] = []
        for width in (80, 120):
            for name, fn in scenes.items():
                svg = export_svg(f"{name}_{width}", fn, width=width)
                written.append(svg)
                png = rasterize_playwright(svg)
                if png is not None:
                    written.append(png)

    print("Wrote:", file=sys.stderr)
    for p in written:
        try:
            print(f"  {p.relative_to(ROOT)}", file=sys.stderr)
        except ValueError:
            print(f"  {p}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
