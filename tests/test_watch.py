"""Phase 6b ``scope watch`` — follow, filters, knight, Textual pilot (fake HOME)."""

from __future__ import annotations

import asyncio
import builtins
import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.activity.follow import JsonlFollower
from scope.activity.severity import Severity
from scope.activity.summary import summarize_events
from scope.cli.main import app as cli_app
from scope.config.paths import scope_paths
from scope.watch.filters import (
    WatchFilters,
    event_matches,
    filter_events,
    severity_style_name,
)
from scope.watch.knight import KnightMachine, KnightMood
from scope.watch.protection import AgentProtection, ProtectionSnapshot

runner = CliRunner()


def _write_jsonl(path: Path, events: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for event in events:
            fh.write(json.dumps(event) + "\n")


def test_jsonl_follower_missing_and_append(tmp_path: Path) -> None:
    log = tmp_path / "activity.jsonl"
    follower = JsonlFollower(log)
    assert follower.poll() == []
    assert follower.stats.missing is True

    _write_jsonl(
        log,
        [
            {"type": "a", "severity": "harmless"},
            {"type": "b", "severity": "medium", "permission": "deny"},
        ],
    )
    got = follower.poll()
    assert len(got) == 2
    assert got[0]["type"] == "a"
    assert follower.stats.missing is False

    with log.open("a", encoding="utf-8") as fh:
        fh.write('{"type":"partial"')
    assert follower.poll() == []
    with log.open("a", encoding="utf-8") as fh:
        fh.write("}\n")
    assert follower.poll()[0]["type"] == "partial"


def test_jsonl_follower_truncation_rotation(tmp_path: Path) -> None:
    log = tmp_path / "activity.jsonl"
    follower = JsonlFollower(log)
    _write_jsonl(log, [{"type": "one", "pad": "x" * 40}])
    assert len(follower.poll()) == 1
    # Shorter rewrite → size < offset (in-place truncate detection).
    log.write_text(json.dumps({"type": "two"}) + "\n", encoding="utf-8")
    got = follower.poll()
    assert len(got) == 1
    assert got[0]["type"] == "two"
    assert follower.stats.rotations >= 1


def test_watch_filters_adapter_severity_rule_text() -> None:
    events = [
        {
            "adapter": "cursor",
            "severity": "harmless",
            "rule_id": "default.allow",
            "reason": "ok",
        },
        {
            "adapter": "codex",
            "severity": "high",
            "rule_id": "fs.protected",
            "permission": "deny",
            "path": "/.ssh/id_rsa",
        },
        {
            "adapter": "claude_code",
            "severity": "medium",
            "rule_id": "fs.write_outside_workspace",
            "permission": "deny",
            "reason": "outside write",
        },
    ]
    f = WatchFilters(adapter="codex", min_severity=Severity.HIGH)
    assert [e["adapter"] for e in filter_events(events, f)] == ["codex"]

    f = WatchFilters(min_severity=Severity.MEDIUM, rule_id="write_outside")
    assert len(filter_events(events, f)) == 1

    f = WatchFilters(text="id_rsa")
    assert event_matches(events[1], f)
    assert not event_matches(events[0], f)

    f.cycle_adapter()
    assert f.adapter == "cursor"
    f.cycle_severity()
    assert f.min_severity == Severity.MEDIUM
    assert severity_style_name("severe") == "sev-severe"


def test_summary_counts() -> None:
    events = [
        {"severity": "harmless", "adapter": "cursor"},
        {"severity": "high", "adapter": "codex", "permission": "deny"},
        {"severity": "severe", "adapter": "codex", "permission": "deny"},
    ]
    summary = summarize_events(events)
    assert summary.total == 3
    assert summary.by_severity["high"] == 1
    assert summary.by_severity["severe"] == 1
    assert summary.worst == "severe"
    assert summary.by_adapter["codex"] == 2
    assert summary.blocked == 2


def test_knight_state_machine_idle_block_severe() -> None:
    k = KnightMachine(block_ticks=3, severe_ticks=3)
    assert k.mood == KnightMood.IDLE
    idle = k.tick()
    assert "▄" in idle or "█" in idle

    k.on_event(
        {
            "severity": "medium",
            "permission": "deny",
            "rule_id": "fs.write_outside_workspace",
        }
    )
    assert k.mood == KnightMood.BLOCK
    assert k.flash_severity == "medium"
    for _ in range(3):
        k.tick()
    assert k.mood == KnightMood.IDLE

    k.on_event(
        {"severity": "severe", "permission": "deny", "rule_id": "shell.destructive"}
    )
    assert k.mood == KnightMood.SEVERE
    for _ in range(3):
        k.tick()
    assert k.mood == KnightMood.IDLE

    k.set_inactive(True)
    assert k.mood == KnightMood.INACTIVE
    assert "·" in k.tick() or "." in k.tick()


def _seed_watch_log(log: Path) -> None:
    _write_jsonl(
        log,
        [
            {
                "ts": "2026-12-02T00:00:00Z",
                "type": "policy",
                "adapter": "cursor",
                "severity": "harmless",
                "severity_reason": "rule:default.allow",
                "rule_id": "default.allow",
                "permission": "allow",
            },
            {
                "ts": "2026-12-02T00:00:01Z",
                "type": "policy",
                "adapter": "codex",
                "severity": "high",
                "severity_reason": "rule:fs.protected",
                "rule_id": "fs.protected",
                "permission": "deny",
                "reason": "protected path",
                "path": "~/.ssh/id_rsa",
                "command": "cat ~/.ssh/id_rsa",
            },
        ],
    )


def _protection_snap() -> ProtectionSnapshot:
    return ProtectionSnapshot(
        agents=[
            AgentProtection("cursor", "ok"),
            AgentProtection("claude", "missing"),
            AgentProtection("codex", "inactive", "INACTIVE: untrusted"),
        ],
        any_inactive=True,
    )


def test_format_event_detail_puts_primary_fields_first() -> None:
    from scope.watch.app import format_event_detail

    text = format_event_detail(
        {
            "ts": "2026-12-02T00:00:01Z",
            "type": "policy",
            "profile": "balanced",
            "adapter": "codex",
            "severity": "high",
            "severity_reason": "rule:fs.protected",
            "rule_id": "fs.protected",
            "permission": "deny",
            "reason": "protected path",
            "path": "~/.ssh/id_rsa",
            "command": "cat ~/.ssh/id_rsa",
        }
    )
    # Primary block ordering (labels), before secondary keys like type/permission.
    primary = [
        "severity: high",
        "rule: fs.protected",
        "reason: protected path",
        "path: ~/.ssh/id_rsa",
        "command: cat ~/.ssh/id_rsa",
        "adapter: codex",
        "time: 2026-12-02T00:00:01Z",
        "severity_reason: rule:fs.protected",
    ]
    positions = [text.index(line) for line in primary]
    assert positions == sorted(positions)
    assert text.index("severity: high") < text.index("type: policy")


def test_textual_pilot_filters_and_pause(fake_home: Path) -> None:
    pytest.importorskip("textual")
    from scope.watch.app import ScopeWatchApp

    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    _seed_watch_log(log)
    snap = _protection_snap()
    app = ScopeWatchApp(
        paths,
        log_path=log,
        poll_interval=0.05,
        knight_interval=0.05,
        doctor_fn=lambda: snap,
    )

    async def _run() -> None:
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.25)
            assert len(app.events) >= 2
            assert "INACTIVE" in snap.header_bits()

            await pilot.press("s")
            assert app.filters.min_severity == Severity.MEDIUM
            visible = app._visible_events()
            assert all(e.get("severity") != "harmless" for e in visible)

            await pilot.press("f")
            assert app.filters.adapter == "cursor"

            await pilot.press("p")
            assert app.paused is True
            await pilot.press("c")
            assert app.events == []

            await pilot.press("question_mark")
            assert app.show_help_banner is True

            app.knight.set_inactive(False)
            app.knight.on_event(
                {
                    "severity": "medium",
                    "permission": "deny",
                    "rule_id": "fs.write_outside_workspace",
                }
            )
            assert app.knight.mood == KnightMood.BLOCK

    asyncio.run(_run())


def _assert_primary_fields_visible(app, *, size: tuple[int, int]) -> None:
    """Primary detail lines must fit in the visible detail pane at ``size``."""
    from textual.widgets import Static

    detail = app.query_one("#detail")
    body = app.query_one("#detail-body", Static)
    text = str(body.content)
    for needle in (
        "severity: high",
        "rule: fs.protected",
        "reason: protected path",
        "path: ~/.ssh/id_rsa",
        "command: cat ~/.ssh/id_rsa",
        "adapter: codex",
        "time: 2026-12-02T00:00:01Z",
        "severity_reason: rule:fs.protected",
    ):
        assert needle in text, f"missing {needle!r} in detail content"

    # Visible slice: first N content lines that fit in the panel height.
    visible_lines = max(1, detail.region.height - 1)
    visible_text = "\n".join(text.splitlines()[:visible_lines])
    for needle in (
        "severity: high",
        "rule: fs.protected",
        "reason: protected path",
        "path: ~/.ssh/id_rsa",
        "command: cat ~/.ssh/id_rsa",
        "adapter: codex",
        "time: 2026-12-02T00:00:01Z",
    ):
        assert needle in visible_text, (
            f"{needle!r} not in first {visible_lines} lines at {size}; "
            f"detail.height={detail.region.height} "
            f"layout_wide={app.screen.has_class('wide-layout')}"
        )


def test_enter_opens_detail_and_fields_visible_80x24(fake_home: Path) -> None:
    pytest.importorskip("textual")
    from scope.watch.app import ScopeWatchApp
    from textual.widgets import ListView, Static

    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    _seed_watch_log(log)
    app = ScopeWatchApp(
        paths,
        log_path=log,
        poll_interval=0.05,
        knight_interval=0.05,
        doctor_fn=_protection_snap,
    )

    async def _run() -> None:
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.3)
            assert len(app.events) >= 2
            assert not app.screen.has_class("wide-layout")
            feed = app.query_one("#feed", ListView)
            feed.focus()
            feed.index = 1  # high / fs.protected row
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert app._selected is not None
            assert app._selected.get("severity") == "high"
            assert app._selected.get("rule_id") == "fs.protected"
            body = str(app.query_one("#detail-body", Static).content)
            assert "severity: high" in body
            assert "rule: fs.protected" in body
            detail = app.query_one("#detail")
            # Bottom bar: full terminal width, short height.
            assert detail.region.width == app.size.width
            assert detail.region.height >= 8
            assert detail.region.height < app.size.height // 2
            assert detail.region.y > app.size.height // 3
            _assert_primary_fields_visible(app, size=(80, 24))

    asyncio.run(_run())


def test_detail_fields_visible_120x40_wide_layout(fake_home: Path) -> None:
    pytest.importorskip("textual")
    from scope.watch.app import ScopeWatchApp
    from textual.widgets import ListView

    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    _seed_watch_log(log)
    app = ScopeWatchApp(
        paths,
        log_path=log,
        poll_interval=0.05,
        knight_interval=0.05,
        doctor_fn=_protection_snap,
    )

    async def _run() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.3)
            assert app.screen.has_class("wide-layout")
            feed = app.query_one("#feed", ListView)
            feed.focus()
            feed.index = 1
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            detail = app.query_one("#detail")
            # Right-side panel: narrower than screen, tall (~full content height).
            assert detail.region.width < app.size.width
            assert detail.region.width >= 30
            assert detail.region.height >= app.size.height // 2
            assert detail.region.x > 0
            _assert_primary_fields_visible(app, size=(120, 40))

    asyncio.run(_run())


def test_watch_cli_requires_textual_message(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "textual" or (isinstance(name, str) and name.startswith("textual.")):
            raise ImportError("simulated missing textual")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    sys.modules.pop("textual", None)
    result = runner.invoke(cli_app, ["watch"])
    assert result.exit_code == 1
    combined = (result.stdout or "") + (result.stderr or "")
    assert "scope-guard[watch]" in combined
