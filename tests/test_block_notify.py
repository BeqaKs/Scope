"""Coalesced block-notification state machine (D088) — mirrors Swift BlockAlertCoalescer."""

from __future__ import annotations

from scope.activity.block_notify import (
    DEDUPE_WINDOW_SECONDS,
    FALLBACK_REPOST_SECONDS,
    STABLE_NOTIFICATION_ID,
    BlockNotifyCoalescer,
    DecisionKind,
    agent_display_name,
    format_coalesced_message,
    truncate_detail,
)


def test_stable_id_and_agent_names() -> None:
    assert STABLE_NOTIFICATION_ID == "com.beqaks.scope.guard.blocked"
    assert agent_display_name("cursor") == "Cursor"
    assert agent_display_name("copilot") == "Copilot"
    assert agent_display_name("claude_code") == "Claude Code"
    assert agent_display_name(None) == "Unknown agent"


def test_truncate_detail() -> None:
    assert truncate_detail("rm -rf /tmp/x") == "rm -rf /tmp/x"
    long = "a" * 100
    out = truncate_detail(long, limit=80)
    assert len(out) == 80
    assert out.endswith("...")


def test_format_message_singular_plural() -> None:
    title, body = format_coalesced_message(
        count=1, detail="rm -rf /", adapter="cursor", severity="high"
    )
    assert title == "Scope Guard"
    assert body == "Scope blocked 1 action; latest: rm -rf / (Cursor)"
    title, body = format_coalesced_message(
        count=3, detail="cat ~/.ssh/id_rsa", adapter="copilot", severity="severe"
    )
    assert title == "Scope Guard — severe"
    assert "3 actions" in body
    assert "(Copilot)" in body


def test_ignore_medium_and_paused() -> None:
    c = BlockNotifyCoalescer()
    d = c.consider(
        adapter="cursor",
        rule_id="fs.write_outside_workspace",
        command="touch /tmp/x",
        severity="medium",
        now=0.0,
    )
    assert d.kind is DecisionKind.IGNORE
    assert d.state.count == 0

    d = c.consider(
        adapter="cursor",
        rule_id="shell.destructive",
        command="rm -rf /",
        severity="severe",
        now=1.0,
        paused=True,
    )
    assert d.kind is DecisionKind.IGNORE


def test_dedupe_identical_within_window() -> None:
    c = BlockNotifyCoalescer()
    first = c.consider(
        adapter="cursor",
        rule_id="shell.destructive",
        command="rm -rf /tmp/build",
        severity="severe",
        now=10.0,
    )
    assert first.kind is DecisionKind.POST
    assert first.state.count == 1
    assert first.fallback_banner is True

    dup_at = 10.0 + DEDUPE_WINDOW_SECONDS - 0.1
    dup = c.consider(
        adapter="cursor",
        rule_id="shell.destructive",
        command="rm -rf /tmp/build",
        severity="severe",
        now=dup_at,
    )
    assert dup.kind is DecisionKind.DEDUPED
    assert dup.state.count == 1

    # Sliding window: count again only after quiet for a full dedupe window.
    after = c.consider(
        adapter="cursor",
        rule_id="shell.destructive",
        command="rm -rf /tmp/build",
        severity="severe",
        now=dup_at + DEDUPE_WINDOW_SECONDS + 0.1,
    )
    assert after.kind is DecisionKind.POST
    assert after.state.count == 2


def test_different_rule_or_agent_increments_promptly() -> None:
    c = BlockNotifyCoalescer()
    c.consider(
        adapter="cursor",
        rule_id="shell.destructive",
        command="rm -rf /tmp/a",
        severity="severe",
        now=1.0,
    )
    other_rule = c.consider(
        adapter="cursor",
        rule_id="fs.protected",
        path="~/.ssh/id_rsa",
        severity="high",
        now=1.1,
    )
    assert other_rule.kind is DecisionKind.POST
    assert other_rule.state.count == 2
    assert "id_rsa" in other_rule.body
    assert other_rule.fallback_banner is True  # new kind → surface promptly

    other_agent = c.consider(
        adapter="copilot",
        rule_id="fs.protected",
        path="~/.ssh/id_rsa",
        severity="high",
        now=1.2,
    )
    assert other_agent.kind is DecisionKind.POST
    assert other_agent.state.count == 3
    assert "(Copilot)" in other_agent.body
    assert other_agent.fallback_banner is True


def test_fallback_throttles_same_kind() -> None:
    c = BlockNotifyCoalescer()
    a = c.consider(
        adapter="codex",
        rule_id="shell.destructive",
        command="rm -rf /",
        severity="severe",
        now=100.0,
    )
    assert a.fallback_banner is True
    b = c.consider(
        adapter="codex",
        rule_id="shell.destructive",
        command="rm -rf /var",
        severity="severe",
        now=100.5,
    )
    assert b.kind is DecisionKind.POST
    assert b.state.count == 2
    # Same agent+rule within fallback window → no second osascript banner.
    assert b.fallback_banner is False

    c2 = c.consider(
        adapter="codex",
        rule_id="shell.destructive",
        command="rm -rf /opt",
        severity="severe",
        now=100.0 + FALLBACK_REPOST_SECONDS + 0.1,
    )
    assert c2.fallback_banner is True


def test_acknowledge_resets() -> None:
    c = BlockNotifyCoalescer()
    c.consider(
        adapter="cursor",
        rule_id="shell.destructive",
        command="rm -rf /",
        severity="severe",
        now=1.0,
    )
    assert c.state.count == 1
    c.acknowledge()
    assert c.state.count == 0
    again = c.consider(
        adapter="cursor",
        rule_id="shell.destructive",
        command="rm -rf /",
        severity="severe",
        now=2.0,
    )
    assert again.state.count == 1
    assert again.fallback_banner is True
