"""Console factory — respects NO_COLOR / non-TTY."""

from __future__ import annotations

import os
import sys

from rich.console import Console


def use_color(*, stream=None) -> bool:
    """False when NO_COLOR is set or the stream is not a TTY."""
    if os.environ.get("NO_COLOR", ""):
        return False
    if os.environ.get("SCOPE_FORCE_COLOR", ""):
        return True
    target = stream if stream is not None else sys.stdout
    return bool(getattr(target, "isatty", lambda: False)())


def get_console(
    *,
    width: int | None = None,
    record: bool = False,
    stderr: bool = False,
    force_color: bool | None = None,
) -> Console:
    stream = sys.stderr if stderr else sys.stdout
    color = use_color(stream=stream) if force_color is None else force_color
    kwargs: dict = {
        "file": stream,
        "force_terminal": color,
        "color_system": "truecolor" if color else None,
        "emoji": False,
        "soft_wrap": False,
        "highlight": False,
        "record": record,
    }
    if width is not None:
        kwargs["width"] = width
    return Console(**kwargs)


def console_width(console: Console | None = None) -> int:
    if console is not None:
        return int(console.width)
    return int(get_console().width)
