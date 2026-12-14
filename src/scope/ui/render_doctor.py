"""Pretty `scope doctor` — humanized Agents / Protection / Runtime."""

from __future__ import annotations

import re

from rich.console import Console
from rich.style import Style
from rich.text import Text

from scope.config.paths import ScopePaths
from scope.core.labels import CoverageLabel
from scope.ui.console import console_width, get_console, use_color
from scope.ui.humanize import abbreviate_path, agent_name, fix_note
from scope.ui.theme import DANGER, FG, FG2, FG3, NEUTRAL, OK, WARN
from scope.ui.widgets import agent_pills, cmd_chip, print_section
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
    "tamper_integrity": ("Protection", "Hook tamper hashes"),
    "hook_python_missing": ("Protection", "Hook Python available"),
    "leftover_path_guard": ("Protection", "No rogue path-guard leftovers"),
    "launcher_not_noop": ("Protection", "Launchers call the guard"),
    "scope_install": ("Runtime", "Scope install"),
    "profile_consistency": ("Runtime", "Profile loads"),
    "runtime_source": ("Runtime", "CLI and hook runtime match"),
    "hook_interpreter": ("Runtime", "Hook interpreter"),
    "hook_live": ("Runtime", "Live hook probe"),
    "shell_wrap": ("Runtime", "Shell wrap via scope run"),
    "scope_permissions": ("Runtime", "~/.scope permissions"),
    "scopebar": ("Runtime", "ScopeBar menu app"),
    "running_agent_caveat": ("Runtime", "Restart agent after changes"),
}


def _display_state(label: CoverageLabel, detail: str) -> tuple[str, str]:
    d = detail.lower()
    if label == CoverageLabel.FAILED:
        return "fail", DANGER
    if label == CoverageLabel.UNSUPPORTED:
        return "skip", NEUTRAL
    if label == CoverageLabel.ADVISORY:
        return "skip", NEUTRAL
    if label == CoverageLabel.ENFORCED_VERIFIED:
        return "ok", OK
    if any(x in d for x in ("no last_verify", "run scope verify", "mismatch", "stale", "warn")):
        return "warn", WARN
    if "off (" in d or "not installed" in d:
        return "skip", NEUTRAL
    return "ok", OK


def _fix_for(name: str, state: str, detail: str) -> str:
    if state in {"ok", "skip"}:
        return ""
    d = detail.lower()
    if (
        name
        in {
            "tamper_integrity",
            "scope_permissions",
            "hook_python_missing",
            "leftover_path_guard",
            "launcher_not_noop",
        }
        or "repair" in d
        or "python missing" in d
        or "neuter" in d
    ):
        return "Run scope repair"
    if name == "last_verify" or "verify" in d:
        return "Run scope verify"
    if name == "scopebar" or "scopebar" in d:
        return "brew install --cask beqaks/tap/scope-bar"
    if "init" in d or "not installed" in d or "missing" in d:
        return "Run scope init"
    if "trust" in d or "inactive" in d:
        return "scope setup --adapter codex --trust-codex-hooks"
    if "mismatch" in d or "runtime" in name or "cellar" in d:
        return "Run scope setup --rebuild-runtime"
    if "interpreter" in name or "python" in d:
        return "Run scope init"
    return "Run scope doctor"


def _plain_detail(name: str, state: str, detail: str, *, home: str) -> str:
    """Short human crumb for the default doctor view (no raw paths/ids)."""
    d = detail.strip()
    low = d.lower()

    if name == "scope_install":
        if state == "skip":
            return "not installed"
        # ok: profile=balanced adapters=['cursor']
        adapters = re.findall(r"'([^']+)'", d)
        if not adapters:
            adapters = re.findall(r"adapters=\[([^\]]*)\]", d)
            if adapters:
                adapters = [a.strip().strip("'\"") for a in adapters[0].split(",") if a.strip()]
        n = len(adapters)
        if n:
            return f"profile set · {n} adapter{'s' if n != 1 else ''}"
        if "profile=" in low:
            return "profile set"
        return "installed"

    if name == "cursor_hooks_integrity":
        if state == "ok":
            return "shell, read, MCP, edit"
        if "missing" in low:
            return "hook missing"
        return "check hooks"

    if name == "leftover_path_guard":
        if state == "ok":
            return "none found"
        if state == "fail":
            return "rogue .pth found"
        return "n/a"

    if name == "launcher_not_noop":
        if state == "ok":
            return "hook_runner intact"
        if state == "fail":
            return "neutered (exit 0)"
        return "n/a"

    if name == "cursor_guard_script":
        if "match" in low:
            return "matches package"
        if "missing" in low:
            return "missing"
        return "guard file"

    if name in {"claude_hooks_integrity", "codex_hooks_integrity"}:
        if state == "ok":
            return "hook live"
        if state == "skip":
            return "not installed"
        return "needs attention"

    if name == "codex_hook_trust":
        if state == "ok":
            return "trusted"
        if "inactive" in low or state == "fail":
            return "not trusted yet"
        return "trust status"

    if name == "codex_config":
        return "config found" if state == "ok" else "not installed"

    if name == "side_manifest":
        if state == "ok":
            return "sandbox settings applied"
        return "no manifest"

    if name == "os_sandbox_available":
        m = re.search(r"landlock ABI (\d+)", d, re.I)
        if m:
            return f"Landlock ABI {m.group(1)}"
        if "seatbelt" in low:
            return "Seatbelt available"
        if state == "ok":
            return "available"
        return "unavailable"

    if name == "last_verify":
        if "no last_verify" in low:
            return "not run this session"
        if state == "ok":
            return "probes passed"
        return "needs verify"

    if name == "hardlink_preflight":
        if "clean" in low or "allow" in low:
            return "clean"
        return "review aliases"

    if name == "profile_consistency":
        return "balanced" if "balanced" in low else ("loads" if state == "ok" else "error")

    if name == "runtime_source":
        if "match" in low:
            return "versions match"
        if "mismatch" in low:
            return "version mismatch"
        return "runtime"

    if name == "hook_interpreter":
        return "durable python" if state == "ok" else "check interpreter"

    if name == "hook_live":
        if "allow" in low:
            return "returned allow"
        if "deny" in low:
            return "returned deny"
        return "probe"

    if name == "shell_wrap":
        if "off" in low or state == "skip":
            return "opt-in off"
        if state == "ok":
            return "enabled"
        return "check wrap"

    # Fallback: strip ok: prefix, abbreviate home, drop bracket dumps
    short = d
    if short.lower().startswith("ok:"):
        short = short[3:].strip()
    short = abbreviate_path(short, home)
    short = re.sub(r"adapters=\[[^\]]*\]", "adapters set", short)
    short = re.sub(r"sandbox_keys=\[[^\]]*\]", "sandbox keys set", short)
    short = re.sub(r"last_applied=\[[^\]]*\]", "files applied", short)
    short = re.sub(r"\bD0\d+\b", "", short)
    short = re.sub(r"\s+", " ", short).strip(" ,;")
    return short[:42]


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
    home = str(paths.home)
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
    agent_total = len(snap.agents)
    line.append(
        f"  ·  {ok_agents} of {agent_total} agents ok",
        style=Style(color=FG2),
    )
    con.print(line)
    con.print()

    print_section(con, "Agents", w)
    ordered = []
    by = {a.adapter: a for a in snap.agents}
    for key, label in (("cursor", "Cursor"), ("claude", "Claude Code"), ("codex", "Codex")):
        a = by.get(key)
        ordered.append((label, a.status if a else "missing"))
    core_keys = {"cursor", "claude", "claude_code", "codex"}
    ordered.extend(
        (agent_name(a.adapter), a.status) for a in snap.agents if a.adapter not in core_keys
    )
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
        groups.setdefault(group, []).append((check, title, state, color))

    for group_name in ("Protection", "Runtime"):
        items = groups.get(group_name) or []
        if not items:
            continue
        print_section(con, group_name, w)
        for check, what, state, color in items:
            st = Text(f"{state:>4}", style=Style(bold=True, color=color) if colored else Style(bold=True))
            fix = _fix_for(check.name, state, check.detail)
            if verbose:
                crumb = abbreviate_path(check.detail, home)
            else:
                crumb = _plain_detail(check.name, state, check.detail, home=home)
            row = Text()
            row.append(st)
            row.append("  ")
            row.append(what, style=Style(color=FG) if colored else Style())
            if crumb:
                row.append("  ")
                row.append(crumb, style=Style(color=FG3))
            con.print(row, soft_wrap=False, overflow="ignore", crop=True)
            if fix:
                con.print(Text("        ") + (cmd_chip(fix) if colored else Text(fix)))
        con.print()

    if verbose:
        print_section(con, "Raw checks", w)
        for line in format_doctor(checks).splitlines():
            con.print(Text(abbreviate_path(line, home), style=Style(color=FG2)))
    else:
        con.print(Text("Tip: scope doctor --verbose for raw check ids.", style=Style(color=FG3)))
