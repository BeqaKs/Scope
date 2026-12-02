"""Pretty `scope doctor` — humanized Agents / Protection / Runtime."""

from __future__ import annotations

from rich.console import Console
from rich.style import Style
from rich.table import Table
from rich.text import Text

from scope.config.paths import ScopePaths
from scope.core.labels import CoverageLabel
from scope.ui.console import console_width, get_console, use_color
from scope.ui.humanize import agent_name, fix_note
from scope.ui.theme import CARD, DANGER, FG, FG2, FG3, NEUTRAL, OK, WARN
from scope.ui.widgets import agent_pills, cmd_chip, section_label, truncate
from scope.verification.doctor import DoctorCheck, format_doctor
from scope.watch.protection import protection_snapshot

# Map check → (group, plain-language title). Unlisted checks go under Runtime.
_CHECK_META: dict[str, tuple[str, str]] = {
    "cursor_hooks_integrity": ("Protection", "Cursor hooks present"),
    "cursor_guard_script": ("Protection", "Cursor guard script intact"),
    "claude_hooks_integrity": ("Protection", "Claude Code PreToolUse hook"),
    "codex_hooks_integrity": ("Protection", "Codex PreToolUse hook"),
    "codex_hook_trust": ("Protection", "Codex hook trust"),
    "codex_config": ("Protection", "Codex config"),
    "os_sandbox_available": ("Protection", "OS sandbox available"),
    "last_verify": ("Protection", "OS sandbox session verify"),
    "hardlink_preflight": ("Protection", "Hardlink preflight"),
    "side_manifest": ("Protection", "Managed side manifest"),
    "scope_install": ("Runtime", "Scope install"),
    "profile_consistency": ("Runtime", "Profile loads"),
    "runtime_source": ("Runtime", "CLI and hook runtime match"),
    "hook_interpreter": ("Runtime", "Hook interpreter"),
    "hook_live": ("Runtime", "Live hook probe"),
    "shell_wrap": ("Runtime", "Shell wrap via scope run"),
}


def _display_state(label: CoverageLabel, detail: str) -> tuple[str, str]:
    """Return (ok|warn|skip|fail, color)."""
    d = detail.lower()
    if label == CoverageLabel.FAILED:
        return "fail", DANGER
    if label == CoverageLabel.UNSUPPORTED:
        return "skip", NEUTRAL
    if label == CoverageLabel.ADVISORY:
        return "skip", NEUTRAL
    if label == CoverageLabel.ENFORCED_VERIFIED:
        return "ok", OK
    # configured-unverified
    if any(x in d for x in ("no last_verify", "run scope verify", "mismatch", "stale", "warn")):
        return "warn", WARN
    if "off (" in d or "not installed" in d:
        return "skip", NEUTRAL
    return "ok", OK


def _fix_for(name: str, state: str, detail: str) -> str:
    if state in {"ok", "skip"}:
        return ""
    d = detail.lower()
    if name == "last_verify" or "verify" in d:
        return "Run scope verify"
    if "init" in d or "not installed" in d or "missing" in d:
        return "Run scope init"
    if "trust" in d or "inactive" in d:
        return "In codex, run /hooks and trust Scope guard"
    if "mismatch" in d or "runtime" in name:
        return "Run scope setup --rebuild-runtime"
    return "Run scope doctor"


def render_doctor(
    paths: ScopePaths,
    checks: list[DoctorCheck],
    *,
    verbose: bool = False,
    console: Console | None = None,
    width: int | None = None,
) -> None:
    colored = use_color() if console is None else bool(console.color_system)
    con = console or get_console(width=width)
    w = width or console_width(con)
    snap = protection_snapshot(paths, doctor=lambda p, workspace=None: checks)

    failed = sum(1 for c in checks if c.label == CoverageLabel.FAILED)
    ok_agents = sum(1 for a in snap.agents if a.status == "ok")
    if failed:
        head = ("Install unhealthy", DANGER)
    elif snap.any_inactive:
        head = ("Protection gap", WARN)
    else:
        head = ("Install healthy", OK)

    con.print(Text("DOCTOR", style=Style(bold=True, color=FG) if colored else Style(bold=True)))
    line = Text()
    line.append("● ", style=Style(color=head[1]) if colored else Style())
    line.append(head[0], style=Style(bold=True, color=FG) if colored else Style(bold=True))
    line.append(f"  ·  {ok_agents} of {max(len(snap.agents), 3)} agents ok", style=Style(color=FG2))
    con.print(line)
    con.print()

    con.print(section_label("Agents", w))
    ordered = []
    by = {a.adapter: a for a in snap.agents}
    for key, label in (("cursor", "Cursor"), ("claude", "Claude Code"), ("codex", "Codex")):
        a = by.get(key)
        ordered.append((label, a.status if a else "missing"))
    con.print(agent_pills(ordered, use_color=colored))
    for a in snap.agents:
        note = fix_note(a.adapter, a.status, a.detail)
        if note:
            con.print(Text("  ") + (cmd_chip(note) if colored else Text(note)))
    con.print()

    groups: dict[str, list[tuple[DoctorCheck, str, str, str]]] = {
        "Protection": [],
        "Runtime": [],
    }
    for check in checks:
        meta = _CHECK_META.get(check.name)
        group, title = meta if meta else ("Runtime", check.name.replace("_", " "))
        state, color = _display_state(check.label, check.detail)
        # Soften titles with detail crumbs when ok
        what = title
        if state == "ok" and check.detail and not check.detail.lower().startswith("ok"):
            # keep title short; detail truncated on same line when space
            pass
        groups.setdefault(group, []).append((check, what, state, color))

    for group_name in ("Protection", "Runtime"):
        items = groups.get(group_name) or []
        if not items:
            continue
        con.print(section_label(group_name, w))
        for check, what, state, color in items:
            st = Text(f"{state:>4}", style=Style(bold=True, color=color) if colored else Style(bold=True))
            # Layout: state(4) + space + what + optional detail; fix on next line
            prefix_len = 6
            fix = _fix_for(check.name, state, check.detail)
            detail = check.detail
            # Build one line; truncate detail to fit
            room = max(20, w - prefix_len - len(what) - 3)
            crumb = ""
            if detail and state != "fail":
                # short crumb in parentheses when it adds signal
                short = detail
                if short.lower().startswith("ok:"):
                    short = short[3:].strip()
                crumb = truncate(short, min(room, 48))
            row = Text()
            row.append(st)
            row.append("  ")
            row.append(what, style=Style(color=FG) if colored else Style())
            if crumb:
                row.append("  ", style=Style())
                row.append(crumb, style=Style(color=FG3))
            con.print(row)
            if fix:
                con.print(Text("        ") + (cmd_chip(fix) if colored else Text(fix)))
        con.print()

    if verbose:
        con.print(section_label("Raw checks", w))
        for line in format_doctor(checks).splitlines():
            con.print(Text(line, style=Style(color=FG2)))
    else:
        con.print(Text("Tip: scope doctor --verbose for raw check ids.", style=Style(color=FG3)))
