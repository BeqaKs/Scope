"""Plain three-line CLI errors — no Typer/Rich error box."""

from __future__ import annotations

import sys
from typing import Any


def print_cli_error(
    message: str,
    *,
    why: str | None = None,
    fix: str = "scope --help",
    console: Any | None = None,
) -> None:
    from rich.style import Style
    from rich.text import Text

    from scope.ui.console import get_console, use_color
    from scope.ui.theme import DANGER, FG, FG2, FG3

    colored = use_color(stream=sys.stderr) if console is None else bool(console.color_system)
    con = console or get_console(stderr=True, force_color=colored)
    # Strip leading "Error: " if present
    msg = message.strip()
    if msg.lower().startswith("error:"):
        msg = msg[6:].strip()
    title = Text(f"ERROR  {msg}", style=Style(bold=True, color=DANGER) if colored else Style(bold=True))
    con.print(title)
    con.print(Text(why or "Scope couldn't run that command.", style=Style(color=FG2)))
    fix_line = Text()
    fix_line.append("Fix: ", style=Style(color=FG3))
    fix_line.append(fix, style=Style(bold=True, color=FG) if colored else Style(bold=True))
    con.print(fix_line)


def install_error_formatter() -> None:
    """Replace Typer's rich error panel with our three-line format."""
    try:
        import typer.rich_utils as rich_utils
    except ImportError:
        return

    def _format_error(self) -> None:  # noqa: ANN001
        if self.__class__.__name__ == "NoArgsIsHelpError":
            return
        msg = self.format_message()
        why = None
        fix = "scope --help"
        low = msg.lower()
        if "no such command" in low:
            why = "Scope doesn't know that command."
        elif "no such option" in low:
            why = "That option isn't available here."
        elif "invalid value" in low:
            why = "One of the arguments isn't valid."
        # Prefer command --help when ctx knows the path
        ctx = getattr(self, "ctx", None)
        if ctx is not None:
            try:
                path = ctx.command_path
                opt = ctx.help_option_names[0] if ctx.help_option_names else "--help"
                fix = f"{path} {opt}"
            except Exception:
                pass
        print_cli_error(msg, why=why, fix=fix)

    rich_utils.rich_format_error = _format_error  # type: ignore[assignment]
