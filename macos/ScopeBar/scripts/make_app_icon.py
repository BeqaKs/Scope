#!/usr/bin/env python3
"""Generate ScopeBar AppIcon.icns + master PNG from PixelKnight sprite data.

Source of truth for sprite rows/palette: Sources/ScopeBar/PixelArt.swift
(PixelKnight rest pose). Design (approved): rounded square #111318, sage dashed
ring, crisp nearest-neighbour knight. No gradients/glow/extra details.

Usage (from repo root or this directory):
  python3 macos/ScopeBar/scripts/make_app_icon.py

Writes:
  macos/ScopeBar/AppIcon.icns
  docs/images/scope-bar-icon.png   (1024 master, for README)
"""
from __future__ import annotations

import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except ImportError:
    print(
        "error: Pillow required. Use a throwaway venv, e.g.\n"
        "  python3 -m venv /tmp/scope-icon-venv && "
        "/tmp/scope-icon-venv/bin/pip install pillow && "
        "/tmp/scope-icon-venv/bin/python macos/ScopeBar/scripts/make_app_icon.py",
        file=sys.stderr,
    )
    sys.exit(1)

# --- paths ---
SCRIPT = Path(__file__).resolve()
PKG = SCRIPT.parents[1]  # macos/ScopeBar
REPO = SCRIPT.parents[3]  # repo root
ICNS_OUT = PKG / "AppIcon.icns"
DOCS_PNG = REPO / "docs" / "images" / "scope-bar-icon.png"

# --- design constants (1024 canvas) ---
CANVAS = 1024
INSET = 100
CORNER_R = 185
FILL = (0x11, 0x13, 0x18, 255)  # #111318
SAGE = (0x7D, 0x9C, 0x8A, 255)  # rgb(0.49, 0.61, 0.54)
RING_R = 300
RING_STROKE = 22
DASH_COUNT = 24
DASH_SPAN_DEG = 9
DASH_STEP_DEG = 15
PIXEL = 30
# origin: x = 512 - 8*30, y = 512 - 8*30 + 10
ORIGIN_X = 512 - 8 * PIXEL
ORIGIN_Y = 512 - 8 * PIXEL + 10

# PixelKnight rest pose — mirrored from PixelArt.swift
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
SWORD = (["W"] * 8, 13, 2)
GUARD_BAR = (["GGG", ".g."], 12, 10)
SHIELD = (
    [
        "SSSSS",
        "SsEsS",
        "SEEES",
        "SsEsS",
        ".SSS.",
        "..S..",
    ],
    1,
    8,
)


def _c(r: float, g: float, b: float) -> tuple[int, int, int, int]:
    return (round(r * 255), round(g * 255), round(b * 255), 255)


def palette(accent: tuple[int, int, int, int]) -> dict[str, tuple[int, int, int, int]]:
    """PixelKnight.palette(accent, dim: false) — same channels as Swift."""
    return {
        "P": accent,
        "H": _c(0.784, 0.804, 0.835),
        "h": _c(0.549, 0.576, 0.627),
        "V": _c(0.133, 0.145, 0.169),
        "B": _c(0.663, 0.690, 0.733),
        "b": _c(0.451, 0.478, 0.529),
        "L": _c(0.427, 0.455, 0.510),
        "W": _c(0.902, 0.914, 0.933),
        "G": _c(0.690, 0.553, 0.341),
        "g": _c(0.420, 0.310, 0.180),
        "S": _c(0.290, 0.345, 0.459),
        "s": _c(0.224, 0.267, 0.361),
        "E": accent,
    }


def _draw_layer(
    img: Image.Image,
    rows: list[str],
    dx: int,
    dy: int,
    origin_x: int,
    origin_y: int,
    pixel: int,
    colors: dict[str, tuple[int, int, int, int]],
) -> None:
    px = img.load()
    assert px is not None
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch == ".":
                continue
            color = colors.get(ch)
            if color is None:
                continue
            x0 = origin_x + (x + dx) * pixel
            y0 = origin_y + (y + dy) * pixel
            for yy in range(y0, y0 + pixel):
                for xx in range(x0, x0 + pixel):
                    if 0 <= xx < img.width and 0 <= yy < img.height:
                        px[xx, yy] = color


def draw_knight(
    img: Image.Image,
    origin_x: int,
    origin_y: int,
    pixel: int,
    accent: tuple[int, int, int, int] = SAGE,
) -> None:
    colors = palette(accent)
    _draw_layer(img, BODY, 0, 0, origin_x, origin_y, pixel, colors)
    sword_rows, sdx, sdy = SWORD
    _draw_layer(img, sword_rows, sdx, sdy, origin_x, origin_y, pixel, colors)
    guard_rows, gdx, gdy = GUARD_BAR
    _draw_layer(img, guard_rows, gdx, gdy, origin_x, origin_y, pixel, colors)
    shield_rows, shx, shy = SHIELD
    _draw_layer(img, shield_rows, shx, shy, origin_x, origin_y, pixel, colors)


def draw_rounded_square(
    draw: ImageDraw.ImageDraw,
    size: int,
    inset: float,
    radius: float,
    fill: tuple[int, int, int, int],
) -> None:
    box = [inset, inset, size - inset - 1, size - inset - 1]
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def draw_dashed_ring(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    radius: float,
    stroke: float,
    color: tuple[int, int, int, int],
    *,
    dash_count: int = DASH_COUNT,
    span_deg: float = DASH_SPAN_DEG,
    step_deg: float = DASH_STEP_DEG,
) -> None:
    """24 arcs of span_deg, stepped by step_deg, centered on the circle."""
    if stroke < 0.5 or radius < 1:
        return
    # Pillow arc uses bounding box; width is stroke.
    bbox = [cx - radius, cy - radius, cx + radius, cy + radius]
    for i in range(dash_count):
        start = i * step_deg
        end = start + span_deg
        draw.arc(bbox, start=start, end=end, fill=color, width=max(1, round(stroke)))


def render(size: int, *, simplify_ring: bool | None = None) -> Image.Image:
    """Render icon at `size`×`size`. Geometry scales from the 1024 master."""
    scale = size / CANVAS
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    inset = INSET * scale
    radius = CORNER_R * scale
    draw_rounded_square(draw, size, inset, radius, FILL)

    cx = cy = size / 2
    ring_r = RING_R * scale
    stroke = RING_STROKE * scale

    if simplify_ring is None:
        simplify_ring = size <= 32

    if simplify_ring:
        # Small sizes: fewer/thicker dashes so the ring still reads.
        if size <= 16:
            # Single thin circle — dashes vanish at 16px.
            if stroke >= 0.5:
                bbox = [cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r]
                draw.arc(bbox, 0, 360, fill=SAGE, width=max(1, round(stroke)))
        else:
            draw_dashed_ring(
                draw,
                cx,
                cy,
                ring_r,
                max(1.0, stroke),
                SAGE,
                dash_count=12,
                span_deg=12,
                step_deg=30,
            )
    else:
        draw_dashed_ring(draw, cx, cy, ring_r, stroke, SAGE)

    # Knight: keep integer pixel size for crisp squares.
    pixel = max(1, round(PIXEL * scale))
    # Recompute origin so the 16×16 grid stays centered like the master
    # (master: origin at 512-8*PIXEL (+10 on y)).
    origin_x = round(size / 2 - 8 * pixel)
    origin_y = round(size / 2 - 8 * pixel + 10 * scale)
    draw_knight(img, origin_x, origin_y, pixel)
    return img


# iconutil / Finder expect these names inside AppIcon.iconset
ICONSET_ENTRIES: list[tuple[str, int]] = [
    ("icon_16x16.png", 16),
    ("diana.k@example.org", 32),
    ("icon_32x32.png", 32),
    ("ivan.p@example.net", 64),
    ("icon_128x128.png", 128),
    ("wendy.h@example.net", 256),
    ("icon_256x256.png", 256),
    ("wendy.h@example.net", 512),
    ("icon_512x512.png", 512),
    ("walt.e@example.net", 1024),
]

# PNG-in-ICNS type codes (Apple). iconutil on recent macOS may drop ic10;
# we write the container ourselves so 1024 and every size stay present.
ICNS_PNG_TYPES: list[tuple[bytes, int]] = [
    (b"icp4", 16),   # 16x16
    (b"icp5", 32),   # 32x32
    (b"icp6", 64),   # 64x64
    (b"ic07", 128),  # 128x128
    (b"ic08", 256),  # 256x256
    (b"ic09", 512),  # 512x512
    (b"ic11", 32),   # 16x16@2x
    (b"ic12", 64),   # 32x32@2x
    (b"ic13", 256),  # 128x128@2x
    (b"ic14", 512),  # 256x256@2x
    (b"ic10", 1024), # 512x512@2x / 1024
]


def _png_bytes(size: int) -> bytes:
    buf = io.BytesIO()
    render(size).save(buf, format="PNG")
    return buf.getvalue()


def write_icns(icns_path: Path) -> None:
    """Write a PNG-based .icns with all standard app-icon sizes."""
    chunks: list[bytes] = []
    for itype, size in ICNS_PNG_TYPES:
        png = _png_bytes(size)
        # element = type(4) + length(4, includes header) + payload
        length = 8 + len(png)
        chunks.append(itype + length.to_bytes(4, "big") + png)
    body = b"".join(chunks)
    file_size = 8 + len(body)
    data = b"icns" + file_size.to_bytes(4, "big") + body
    icns_path.parent.mkdir(parents=True, exist_ok=True)
    icns_path.write_bytes(data)


def build_icns(icns_path: Path) -> None:
    """Write AppIcon.iconset (for inspection) then a complete .icns.

    Prefer a hand-built PNG ICNS so walt.e@example.net (ic10) is never
    dropped. Still run iconutil as a sanity check when available; if it
    produces a file missing ic10 we keep the hand-built one.
    """
    tmp = Path(tempfile.mkdtemp(prefix="scopebar-iconset-", dir="/tmp"))
    try:
        iconset = tmp / "AppIcon.iconset"
        iconset.mkdir()
        for name, size in ICONSET_ENTRIES:
            render(size).save(iconset / name, format="PNG")

        write_icns(icns_path)

        # Optional: also try iconutil and prefer it only if it retained ic10.
        iconutil_out = tmp / "AppIcon-iconutil.icns"
        try:
            subprocess.run(
                ["iconutil", "-c", "icns", str(iconset), "-o", str(iconutil_out)],
                check=True,
                capture_output=True,
            )
        except (FileNotFoundError, subprocess.CalledProcessError) as exc:
            print(f"  note: iconutil skipped ({exc})")
            return

        raw = iconutil_out.read_bytes()
        if b"ic10" in raw:
            shutil.copy2(iconutil_out, icns_path)
            print("  using iconutil output (includes ic10)")
        else:
            print("  note: iconutil omitted ic10 — keeping hand-built ICNS")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    print(f"Rendering master {CANVAS}×{CANVAS} …")
    master = render(CANVAS)
    DOCS_PNG.parent.mkdir(parents=True, exist_ok=True)
    master.save(DOCS_PNG, format="PNG")
    print(f"  wrote {DOCS_PNG.relative_to(REPO)}")

    print(f"Building iconset → {ICNS_OUT.relative_to(REPO)} …")
    build_icns(ICNS_OUT)
    print(f"  wrote {ICNS_OUT.relative_to(REPO)} ({ICNS_OUT.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
