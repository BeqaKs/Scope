"""Snapshot-style renderer checks at fixed widths + JSON byte-compat."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

from rich.console import Console
from typer.testing import CliRunner

from scope.activity.recorder import ActivityRecorder
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.models import EvidenceKind
from scope.ui.console import use_color
from scope.ui.humanize import event_title
from scope.ui.render_activity import render_activity
from scope.ui.render_doctor import render_doctor
from scope.ui.render_status import render_status
from scope.verification.doctor import run_doctor
from scope.verification.status_json import doctor_payload, status_payload
from scope.activity.query import query_activity

runner = CliRunner()


def _console(width: int, *, color: bool = True) -> tuple[Console, StringIO]:
    buf = StringIO()
    con = Console(
        file=buf,
        width=width,
        force_terminal=color,
        color_system="truecolor" if color else None,
        emoji=False,
        highlight=False,
    )
    return con, buf


def test_use_color_respects_no_color(monkeypatch) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("SCOPE_FORCE_COLOR", raising=False)
    assert use_color() is False


def test_status_render_shield_down_and_on_guard(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    con, buf = _console(100)
    render_status(paths, verbose=False, console=con, width=100)
    text = buf.getvalue()
    assert "SCOPE" in text
    assert ("SHIELD DOWN" in text) or ("Exposed" in text) or ("Protected" in text) or ("█" in text)
    assert "Agents" in text.upper() or "AGENTS" in text
    # No capability matrix by default
    assert "configured-unverified" not in text

    # After setup → ON GUARD-ish / protected language
    (fake_home / ".cursor").mkdir(exist_ok=True)
    result = runner.invoke(app, ["setup", "--adapter", "cursor"])
    assert result.exit_code == 0, result.stdout
    con2, buf2 = _console(100)
    render_status(paths, verbose=False, console=con2, width=100)
    text2 = buf2.getvalue()
    assert "Protected" in text2
    assert "Cursor" in text2
    # Wide console uses block banner (no plain "ON GUARD" duplicate)
    assert "█" in text2
    assert "SHIELD DOWN" not in text2


def test_status_narrow_width_no_crash(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    con, buf = _console(80)
    render_status(paths, console=con, width=80)
    assert "SCOPE" in buf.getvalue() or "SHIELD" in buf.getvalue() or "ON GUARD" in buf.getvalue()


def test_status_verbose_includes_matrix(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    runner.invoke(app, ["setup", "--adapter", "cursor"])
    result = runner.invoke(app, ["status", "--verbose"])
    assert result.exit_code == 0, result.stdout
    assert "Capability" in result.stdout or "configured-unverified" in result.stdout or "advisory" in result.stdout


def test_doctor_humanized_no_raw_ids_by_default(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    runner.invoke(app, ["setup", "--adapter", "cursor"])
    paths = scope_paths()
    checks = run_doctor(paths)
    for width in (80, 120):
        con, buf = _console(width)
        render_doctor(paths, checks, verbose=False, console=con, width=width)
        text = buf.getvalue()
        assert "DOCTOR" in text
        assert "Protection" in text or "PROTECTION" in text
        assert "Runtime" in text or "RUNTIME" in text
        assert "Cursor" in text and "Claude Code" in text and "Codex" in text
        # raw ids / dumps should not appear in default view
        assert "runtime_source" not in text
        assert "claude_hooks_integrity" not in text
        assert "sandbox_keys=" not in text
        assert "adapters=[" not in text
        assert "D017" not in text
        assert "HookFile" not in text
        assert "Tip: scope doctor --verbose" in text
        # no leftover short rule line (wrap stub)
        lines = [ln.rstrip() for ln in text.splitlines()]
        short_rules = [ln for ln in lines if ln and set(ln) <= set("─- ") and 4 <= len(ln.strip(" ")) <= 40]
        assert short_rules == [], short_rules


def test_doctor_verbose_shows_raw(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    result = runner.invoke(app, ["doctor", "--verbose"])
    assert "scope_install" in result.stdout or "Raw checks" in result.stdout


def test_activity_severity_and_badges(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    rec = ActivityRecorder(log)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    # Emit via recorder then patch severity/rule by writing JSONL directly for control
    events = [
        {
            "ts": now,
            "type": "apply_profile",
            "severity": "harmless",
            "evidence": "observed",
            "adapter": "cursor",
        },
        {
            "ts": now,
            "type": "policy_decision",
            "permission": "deny",
            "blocked": True,
            "rule_id": "shell.destructive",
            "severity": "severe",
            "adapter": "cursor",
            "command": "rm -rf /tmp/x",
            "evidence": "observed",
        },
        {
            "ts": now,
            "type": "policy_decision",
            "permission": "deny",
            "blocked": True,
            "rule_id": "fs.protected",
            "severity": "high",
            "adapter": "claude_code",
            "path": str(fake_home / ".ssh" / "id_ed25519"),
            "evidence": "observed",
        },
        {
            "ts": now,
            "type": "policy_decision",
            "permission": "deny",
            "blocked": True,
            "rule_id": "fs.write_outside_workspace",
            "severity": "medium",
            "adapter": "cursor",
            "path": str(fake_home / "Documents" / "x.txt"),
            "evidence": "observed",
        },
        {
            "ts": now,
            "type": "policy_decision",
            "permission": "deny",
            "blocked": True,
            "rule_id": "fs.write_outside_workspace",
            "severity": "medium",
            "adapter": "cursor",
            "path": str(fake_home / "Documents" / "x.txt"),
            "evidence": "observed",
        },
    ]
    log.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    result = query_activity(log, limit=50)
    con, buf = _console(100)
    render_activity(paths, result, console=con, width=100)
    text = buf.getvalue()
    assert "Blocked destructive command" in text
    assert "[SEVERE]" in text
    assert "Blocked read of" in text
    assert "[HIGH]" in text
    assert "Blocked write outside workspace" in text
    assert "[MEDIUM]" in text
    assert "×2" in text
    assert "TODAY" in text
    assert "--min-severity" in text
    # Fixed-width badges: ] should share a column (HARMLESS is longest)
    import re
    plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
    badge_lines = [ln for ln in plain.splitlines() if "[MEDIUM]" in ln or "[HIGH]" in ln or "[SEVERE]" in ln or "[HARMLESS]" in ln]
    ends = {ln.rstrip().rfind("]") for ln in badge_lines}
    assert len(ends) == 1, badge_lines
    assert "[HARMLESS]" in plain


def test_activity_badge_gap_from_meta(fake_home: Path) -> None:
    """Meta column and badge token must keep ≥2 spaces (incl. HARMLESS at 120)."""
    import re

    from scope.ui.widgets import BADGE_GAP

    assert BADGE_GAP >= 2
    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    events = [
        {
            "ts": now,
            "type": "apply_profile",
            "severity": "harmless",
            "evidence": "observed",
            "adapter": "cursor",
        },
        {
            "ts": now,
            "type": "policy_decision",
            "permission": "deny",
            "blocked": True,
            "rule_id": "shell.destructive",
            "severity": "severe",
            "adapter": "cursor",
            "command": "rm -rf /tmp/x",
            "evidence": "observed",
        },
        {
            "ts": now,
            "type": "policy_decision",
            "permission": "deny",
            "blocked": True,
            "rule_id": "fs.protected",
            "severity": "high",
            "adapter": "claude_code",
            "path": str(fake_home / ".ssh" / "id_ed25519"),
            "evidence": "observed",
        },
        {
            "ts": now,
            "type": "policy_decision",
            "permission": "deny",
            "blocked": True,
            "rule_id": "fs.write_outside_workspace",
            "severity": "medium",
            "adapter": "cursor",
            "path": str(fake_home / "Documents" / "x.txt"),
            "evidence": "observed",
        },
    ]
    log.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    result = query_activity(log, limit=50)
    for width in (80, 120):
        con, buf = _console(width)
        render_activity(paths, result, console=con, width=width)
        plain = re.sub(r"\x1b\[[0-9;]*m", "", buf.getvalue())
        badge_lines = [
            ln
            for ln in plain.splitlines()
            if any(tok in ln for tok in ("[HARMLESS]", "[MEDIUM]", "[HIGH]", "[SEVERE]"))
        ]
        assert badge_lines, width
        for ln in badge_lines:
            # Find the '[' of the badge and ensure ≥ BADGE_GAP spaces before it
            i = ln.rfind("[")
            assert i >= BADGE_GAP, (width, ln)
            assert ln[i - BADGE_GAP : i] == " " * BADGE_GAP, (width, repr(ln))


def test_activity_no_color_has_no_ansi(fake_home: Path, monkeypatch) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("SCOPE_FORCE_COLOR", raising=False)
    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    log.write_text(
        json.dumps(
            {
                "ts": "2026-12-02T12:00:00+00:00",
                "type": "apply_profile",
                "severity": "harmless",
                "evidence": "observed",
                "adapter": "cursor",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, ["activity"])
    assert result.exit_code == 0
    assert "\x1b[" not in result.stdout
    assert "Scope profile applied" in result.stdout or "WATCH" in result.stdout.upper()


def test_json_outputs_unchanged_shape(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    runner.invoke(app, ["setup", "--adapter", "cursor"])
    paths = scope_paths()
    status = status_payload(paths)
    doctor = doctor_payload(paths)
    r1 = runner.invoke(app, ["status", "--json"])
    r2 = runner.invoke(app, ["doctor", "--json"])
    assert r1.exit_code == 0
    p1 = json.loads(r1.stdout)
    p2 = json.loads(r2.stdout)
    assert set(p1.keys()) == set(status.keys())
    assert set(p2.keys()) >= {"checks", "agents", "ok", "version", "scope_home"}
    assert isinstance(p1["rows"], list)
    assert isinstance(p2["checks"], list)


def test_error_format_no_typer_box(fake_home: Path) -> None:
    result = runner.invoke(app, ["nosuch"])
    assert result.exit_code != 0
    out = (result.stdout or "") + (result.stderr or "")
    assert "ERROR" in out
    assert "No such command" in out or "nosuch" in out
    # Old rich panel title
    assert "╭─" not in out and "╭─ Error" not in out

def test_status_section_headers_no_short_rule(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    runner.invoke(app, ["setup", "--adapter", "cursor"])
    paths = scope_paths()
    con, buf = _console(120)
    render_status(paths, console=con, width=120)
    import re
    plain = re.sub(r"\x1b\[[0-9;]*m", "", buf.getvalue())
    lines = [ln.rstrip() for ln in plain.splitlines()]
    short = [ln for ln in lines if ln and set(ln) <= set("─- ") and 4 <= len(ln.strip()) <= 40]
    assert short == [], short
    # Block banner present without duplicate plain line immediately after
    assert any("█" in ln for ln in lines)
    # Plain ON GUARD must not appear as its own line when banner fits
    assert "ON GUARD" not in lines


def test_doctor_plain_detail_no_tmp_paths(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    runner.invoke(app, ["setup", "--adapter", "cursor"])
    result = runner.invoke(app, ["doctor"])
    assert "/tmp/" not in result.stdout
    assert "sandbox_keys=" not in result.stdout

