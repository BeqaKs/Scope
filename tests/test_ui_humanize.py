"""Humanizer + collapse — mirrors ScopeBar EventHumanizer fixtures."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from scope.ui.humanize import (
    collapse_events,
    event_title,
    relative_time,
    agent_name,
)


def test_blocked_write_outside_workspace_title() -> None:
    title = event_title(
        {
            "type": "policy_decision",
            "permission": "deny",
            "rule_id": "fs.write_outside_workspace",
            "blocked": True,
        }
    )
    assert title == "Blocked write outside workspace"


def test_destructive_and_protected_titles() -> None:
    assert (
        event_title(
            {
                "permission": "deny",
                "rule_id": "shell.destructive",
                "blocked": True,
            }
        )
        == "Blocked destructive command"
    )
    assert (
        event_title(
            {
                "permission": "deny",
                "rule_id": "fs.protected",
                "path": "/home/x/.ssh/id_ed25519",
                "blocked": True,
            }
        )
        == "Blocked read of SSH key"
    )


def test_collapse_adjacent() -> None:
    events = [
        {"adapter": "cursor", "rule_id": "a", "type": "policy_decision", "permission": "deny", "severity": "medium"},
        {"adapter": "cursor", "rule_id": "a", "type": "policy_decision", "permission": "deny", "severity": "medium"},
        {"adapter": "cursor", "rule_id": "b", "type": "policy_decision", "permission": "deny", "severity": "high"},
    ]
    out = collapse_events(events)
    assert len(out) == 2
    assert out[0][1] == 2
    assert out[1][1] == 1


def test_relative_time_and_agent() -> None:
    now = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
    ts = (now - timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    assert relative_time(ts, now=now) == "2m ago"
    assert agent_name("claude_code") == "Claude Code"
    assert agent_name("claude") == "Claude Code"
