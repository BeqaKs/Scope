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
from scope.ui.humanize import event_title
from scope.watch.filters import (
    WatchFilters,
    event_matches,
    filter_events,
    severity_style_name,
)
from scope.watch.knight import KnightMachine, KnightMood
from scope.watch.present import (
    empty_state_message,
    format_event_detail,
    format_feed_row,
    hidden_harmless_count,
    watch_headline,
)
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
    log.write_text(json.dumps({"type": "two"}) + "\n", encoding="utf-8")
    got = follower.poll()
    assert len(got) == 1
    assert got[0]["type"] == "two"
    assert follower.stats.rotations >= 1


def test_watch_filters_default_medium_and_cycle() -> None:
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
    f = WatchFilters()
    assert f.min_severity == Severity.MEDIUM
    assert [e["adapter"] for e in filter_events(events, f)] == ["codex", "claude_code"]
    assert hidden_harmless_count(events, f.min_severity) == 1

    f = WatchFilters(adapter="codex", min_severity=Severity.HIGH)
    assert [e["adapter"] for e in filter_events(events, f)] == ["codex"]

    f = WatchFilters(min_severity=Severity.MEDIUM, rule_id="write_outside")
    assert len(filter_events(events, f)) == 1

    f = WatchFilters(text="id_rsa")
    assert event_matches(events[1], f)
    assert not event_matches(events[0], f)

    f = WatchFilters()
    f.cycle_adapter()
    assert f.adapter == "cursor"
    f.cycle_severity()
    assert f.min_severity == Severity.HIGH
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
    assert "▄" in idle or "█" in idle or "#" in idle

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
    assert "#" in k.tick() or "·" in k.tick() or "." in k.tick()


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
            {
                "ts": "2026-12-02T00:00:02Z",
                "type": "policy",
                "adapter": "cursor",
                "severity": "medium",
                "severity_reason": "rule:fs.write_outside_workspace",
                "rule_id": "fs.write_outside_workspace",
                "permission": "deny",
                "path": "/tmp/out.txt",
            },
        ],
    )


def _protection_ok() -> ProtectionSnapshot:
    return ProtectionSnapshot(
        agents=[
            AgentProtection("cursor", "ok"),
            AgentProtection("claude", "ok"),
            AgentProtection("codex", "ok"),
        ],
        any_inactive=False,
    )


def _protection_gap() -> ProtectionSnapshot:
    return ProtectionSnapshot(
        agents=[
            AgentProtection("cursor", "ok"),
            AgentProtection("claude", "missing"),
            AgentProtection("codex", "inactive", "INACTIVE: untrusted"),
        ],
        any_inactive=True,
    )


def test_present_humanized_detail_and_feed_row() -> None:
    event = {
        "ts": "2026-12-02T00:00:01Z",
        "type": "policy",
        "adapter": "codex",
        "severity": "high",
        "severity_reason": "rule:fs.protected",
        "rule_id": "fs.protected",
        "permission": "deny",
        "path": "/home/user/.ssh/id_rsa",
        "command": "cat ~/.ssh/id_rsa",
    }
    plain = format_event_detail(event, home="/home/user", use_color=False).plain
    assert "Blocked read of SSH key" in plain
    assert "Attempted:" in plain
    assert "~/.ssh/id_rsa" in plain
    assert "/home/user" not in plain.split("Rule", 1)[0]
    assert "Agent:" in plain and "Codex" in plain
    agent_line = [ln for ln in plain.splitlines() if ln.startswith("Agent:")][0]
    assert "  · " not in agent_line
    assert " · " in agent_line
    assert "Severity:" in plain
    # Compact pill at the aligned value column (not the feed badge's rjust pad).
    sev_line = [ln for ln in plain.splitlines() if "Severity:" in ln][0]
    assert sev_line.rstrip().endswith("[HIGH]")
    assert sev_line.index("[") == 11
    why_line = [ln for ln in plain.splitlines() if ln.startswith("Why:")][0]
    assert "Touched a protected path" in why_line
    assert "Decision:" in plain and "deny" in plain
    assert "Rule:" in plain and "fs.protected" in plain
    assert "rule_id:" not in plain
    # Aligned label column.
    labels = ["Attempted:", "Agent:", "Severity:", "Why:", "Decision:", "Rule:"]
    for lab in labels:
        line = [ln for ln in plain.splitlines() if ln.startswith(lab[: lab.index(":")])][0]
        assert line.index(":") == len(lab) - 1 or line[:10].endswith(":")

    # Hang-indent: wrapped Why values stay under the value column.
    narrow = format_event_detail(event, home="/home/user", use_color=False, value_width=24).plain
    why_lines = []
    capture = False
    for ln in narrow.splitlines():
        if ln.startswith("Why:"):
            capture = True
            why_lines.append(ln)
            continue
        if capture:
            if ln[:1].isalpha() and ":" in ln[:12]:
                break
            why_lines.append(ln)
    assert len(why_lines) >= 2
    for cont in why_lines[1:]:
        assert cont.startswith(" " * 11), repr(cont)

    row = format_feed_row(event, 2, use_color=False, row_width=72).plain
    assert event_title(event) in row
    assert "×2" in row
    assert "Codex" in row
    assert "[HIGH]" in row
    # Tight width still keeps ×N and aligns badge ].
    tight = format_feed_row(
        {
            **event,
            "rule_id": "fs.write_outside_workspace",
            "severity": "medium",
            "path": "/tmp/out.txt",
        },
        2,
        use_color=False,
        row_width=56,
    ).plain
    assert "×2" in tight
    assert tight.index("]") == 55
    assert len(tight) == 56

    # Badge and meta are fixed columns — ] edges share an index across severities.
    high_row = format_feed_row(event, 1, use_color=False, row_width=72).plain
    med = dict(event)
    med["severity"] = "medium"
    med_row = format_feed_row(med, 1, use_color=False, row_width=72).plain
    write = dict(event)
    write["severity"] = "medium"
    write["rule_id"] = "fs.write_outside_workspace"
    write["path"] = "/tmp/out.txt"
    write_row = format_feed_row(write, 2, use_color=False, row_width=72).plain
    assert high_row.index("]") == med_row.index("]") == write_row.index("]")
    assert len(high_row) == len(med_row) == len(write_row) == 72
    # Meta column right edge (char before the badge gap) aligns across rows.
    from scope.ui.widgets import BADGE_GAP, BADGE_WIDTH

    meta_end = -(BADGE_WIDTH + BADGE_GAP)
    for r in (high_row, med_row, write_row):
        assert r[meta_end : meta_end + BADGE_GAP] == " " * BADGE_GAP
    assert high_row[meta_end - 1] == med_row[meta_end - 1] == write_row[meta_end - 1]


def test_watch_headline_states() -> None:
    ok = _protection_ok()
    gap = _protection_gap()
    assert watch_headline(gap, [])[0] == "SHIELD DOWN"
    assert watch_headline(ok, [])[0] == "ON GUARD"
    hold = watch_headline(
        ok,
        [{"severity": "high", "permission": "deny", "blocked": True}],
    )
    assert hold[0] == "HOLD THE LINE!"
    msg = empty_state_message(Severity.MEDIUM)
    assert "Medium" in msg
    assert "or above" in msg


def test_textual_pilot_default_hides_harmless(fake_home: Path, monkeypatch) -> None:
    pytest.importorskip("textual")
    monkeypatch.delenv("NO_COLOR", raising=False)
    from scope.watch.app import ScopeWatchApp

    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    _seed_watch_log(log)
    snap = _protection_ok()
    app = ScopeWatchApp(
        paths,
        log_path=log,
        poll_interval=0.05,
        knight_interval=0.05,
        doctor_fn=lambda: snap,
        colored=True,
    )

    async def _run() -> None:
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause(0.3)
            assert len(app.events) >= 3
            assert app.filters.min_severity == Severity.MEDIUM
            visible = app._visible_events()
            assert all(e.get("severity") != "harmless" for e in visible)
            assert hidden_harmless_count(app.events, app.filters.min_severity) >= 1

            from textual.widgets import Static

            hint = str(app.query_one("#filter-hint", Static).content)
            assert "hiding" in hint and "harmless" in hint and "s to show" in hint
            # Hint lives on the feed panel header, not the hero.
            assert app.query_one("#filter-hint").parent.id == "feed-header"
            assert "● Cursor" in str(app.query_one("#agents", Static).content)
            detail = str(app.query_one("#detail-body", Static).content)
            assert "Blocked" in detail or "Flagged" in detail or "Allowed" in detail
            assert "Rule:" in detail
            assert "rule_id:" not in detail
            assert "Why:" in detail

            await pilot.press("s")
            assert app.filters.min_severity == Severity.HIGH
            await pilot.press("f")
            assert app.filters.adapter == "cursor"
            await pilot.press("p")
            assert app.paused is True
            await pilot.press("c")
            assert app.events == []
            empty = str(app.query_one("#empty", Static).content)
            assert "All quiet" in empty
            assert "press s to show harmless" in empty
            assert "▀" not in empty and "█" not in empty
            assert app.query_one("#detail").display is False
            assert "Nothing to inspect" in str(
                app.query_one("#detail-body", Static).content
            )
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


def test_wide_layout_threshold(fake_home: Path, monkeypatch) -> None:
    """100 cols stays stacked so feed titles keep room; 120 gets side-by-side."""
    pytest.importorskip("textual")
    monkeypatch.delenv("NO_COLOR", raising=False)
    from scope.watch.app import ScopeWatchApp

    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    _seed_watch_log(log)

    async def _at(size: tuple[int, int], *, wide: bool) -> None:
        app = ScopeWatchApp(
            paths,
            log_path=log,
            poll_interval=0.05,
            knight_interval=0.05,
            doctor_fn=_protection_ok,
            colored=True,
        )
        async with app.run_test(size=size) as pilot:
            await pilot.pause(0.25)
            assert app.screen.has_class("wide-layout") is wide

    asyncio.run(_at((100, 30), wide=False))
    asyncio.run(_at((120, 30), wide=True))


def test_highlight_shows_humanized_detail_120x30(fake_home: Path, monkeypatch) -> None:
    pytest.importorskip("textual")
    monkeypatch.delenv("NO_COLOR", raising=False)
    from textual.widgets import ListView, Static

    from scope.watch.app import ScopeWatchApp

    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    _seed_watch_log(log)
    app = ScopeWatchApp(
        paths,
        log_path=log,
        poll_interval=0.05,
        knight_interval=0.05,
        doctor_fn=_protection_ok,
        colored=True,
    )

    async def _run() -> None:
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause(0.3)
            assert app.screen.has_class("wide-layout")
            feed = app.query_one("#feed", ListView)
            feed.focus()
            # Prefer the high/fs.protected row if present.
            for idx, child in enumerate(feed.children):
                if getattr(child, "event", {}).get("rule_id") == "fs.protected":
                    feed.index = idx
                    break
            await pilot.pause()
            body = str(app.query_one("#detail-body", Static).content)
            assert "Blocked read of SSH key" in body
            assert "Attempted:" in body
            assert "Agent:" in body and "Codex" in body
            assert "[HIGH]" in body
            assert "Touched a protected path" in body
            assert "Decision:" in body and "deny" in body
            assert "Why:" in body
            assert "Rule:" in body and "fs.protected" in body
            assert "rule_id:" not in body
            assert "  · " not in body
            detail = app.query_one("#detail")
            assert detail.region.width < app.size.width
            assert detail.region.width >= 30

    asyncio.run(_run())


def test_headline_widget_rows_match_render_headline(
    fake_home: Path, monkeypatch
) -> None:
    pytest.importorskip("textual")
    monkeypatch.delenv("NO_COLOR", raising=False)
    from textual.widgets import Static

    from scope.watch.app import ScopeWatchApp

    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    _seed_watch_log(log)
    app = ScopeWatchApp(
        paths,
        log_path=log,
        poll_interval=0.05,
        knight_interval=0.05,
        doctor_fn=_protection_ok,
        colored=True,
    )

    async def _run() -> None:
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause(0.35)
            got = app.headline_row_strings()
            expected = app.expected_headline_row_strings()
            assert got == expected
            assert got, "headline rows should not be empty"
            # Widget shows the same half-block strings (NBSP normalized to space).
            assert app.headline_widget_row_strings() == expected
            assert any("█" in line or "▀" in line or "ON GUARD" in line for line in got)
            styles = app.query_one("#headline", Static).styles
            wrap = str(styles.text_wrap)
            assert "nowrap" in wrap.lower() or getattr(styles.text_wrap, "name", "") == "NOWRAP"
            # Full 3-row banner fits — hero top padding keeps the first pixel row.
            headline = app.query_one("#headline", Static)
            assert headline.region.height >= 3
            assert headline.region.y >= 1
            hero = app.query_one("#hero")
            assert hero.region.height >= 12

    asyncio.run(_run())


def test_feed_columns_stable_under_highlight(fake_home: Path, monkeypatch) -> None:
    pytest.importorskip("textual")
    monkeypatch.delenv("NO_COLOR", raising=False)
    from textual.widgets import Label, ListView

    from scope.watch.app import ScopeWatchApp

    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    _seed_watch_log(log)
    app = ScopeWatchApp(
        paths,
        log_path=log,
        poll_interval=0.05,
        knight_interval=0.05,
        doctor_fn=_protection_ok,
        colored=True,
    )

    async def _run() -> None:
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause(0.35)
            feed = app.query_one("#feed", ListView)
            rows = [str(child.query_one(Label).content) for child in feed.children]
            assert len(rows) >= 2
            ends = [r.index("]") for r in rows]
            assert len(set(ends)) == 1
            # Highlight must not change the label text columns.
            feed.index = 0
            await pilot.pause()
            after = [str(child.query_one(Label).content) for child in feed.children]
            assert [r.index("]") for r in after] == ends
            assert after == rows
            # Accent gutter is always reserved (selected + unselected).
            for child in feed.children:
                assert "wide" in str(child.styles.border_left).lower()

    asyncio.run(_run())


def test_knight_timer_paused_while_idle(fake_home: Path, monkeypatch) -> None:
    """Idle watch must not wake the knight timer; shield moods resume it."""
    pytest.importorskip("textual")
    monkeypatch.delenv("NO_COLOR", raising=False)
    from scope.watch.app import ScopeWatchApp
    from scope.watch.knight import KnightMood

    paths = scope_paths()
    paths.ensure()
    log = paths.logs_dir / "activity.jsonl"
    # Quiet harmless-only log so mood settles idle after mount.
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
            }
        ],
    )
    app = ScopeWatchApp(
        paths,
        log_path=log,
        poll_interval=0.05,
        knight_interval=0.05,
        doctor_fn=_protection_ok,
        colored=True,
    )
    ticks = {"n": 0}
    orig = app._tick_knight

    def wrapped() -> None:
        ticks["n"] += 1
        orig()

    app._tick_knight = wrapped  # type: ignore[method-assign]

    async def _run() -> None:
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause(0.4)
            assert app.knight.mood in {KnightMood.IDLE, KnightMood.INACTIVE}
            assert app._knight_timer is not None
            assert not app._knight_timer._active.is_set()
            before = ticks["n"]
            await pilot.pause(0.35)
            assert ticks["n"] == before  # paused: no further ticks

            # Inject a deny so the shield mood resumes the timer.
            with log.open("a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {
                            "ts": "2026-12-02T00:01:00Z",
                            "type": "policy",
                            "adapter": "codex",
                            "severity": "high",
                            "severity_reason": "rule:fs.protected",
                            "rule_id": "fs.protected",
                            "permission": "deny",
                            "path": str(fake_home / ".ssh" / "id_rsa"),
                        }
                    )
                    + "\n"
                )
            await pilot.pause(0.25)
            assert app.knight.mood in {KnightMood.BLOCK, KnightMood.SEVERE}
            assert app._knight_timer._active.is_set()
            mid = ticks["n"]
            await pilot.pause(0.25)
            assert ticks["n"] > mid  # resumed: ticks fire during shield

    asyncio.run(_run())


def test_knight_render_text_does_not_advance_mood() -> None:
    k = KnightMachine(block_ticks=3, severe_ticks=3)
    k.on_event(
        {
            "severity": "medium",
            "permission": "deny",
            "rule_id": "fs.write_outside_workspace",
        }
    )
    assert k.mood == KnightMood.BLOCK
    assert k.ticks_in_mood == 0
    k.render_text(color=False)
    k.render_text(color=False)
    assert k.mood == KnightMood.BLOCK
    assert k.ticks_in_mood == 0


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


def test_app_format_event_detail_plain_export() -> None:
    from scope.watch.app import format_event_detail as plain_detail

    text = plain_detail(
        {
            "ts": "2026-12-02T00:00:01Z",
            "adapter": "codex",
            "severity": "high",
            "severity_reason": "rule:fs.protected",
            "rule_id": "fs.protected",
            "permission": "deny",
            "path": "~/.ssh/id_rsa",
        },
        use_color=False,
    )
    assert isinstance(text, str)
    assert "Blocked read of SSH key" in text
    assert "Rule:" in text and "fs.protected" in text
    assert "rule_id:" not in text
