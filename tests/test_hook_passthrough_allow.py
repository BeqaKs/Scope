"""D031: Claude/Codex allow must not emit permissionDecision allow."""

from __future__ import annotations

import json

from scope.adapters.hook_wire import claude_or_codex_wire, wire_has_permission_decision


def test_allow_emits_no_permission_decision() -> None:
    stdout, code = claude_or_codex_wire(
        {"permission": "allow", "rule_id": "default.allow", "reason": "ok"}
    )
    assert code == 0
    assert stdout == ""
    assert not wire_has_permission_decision(stdout)


def test_deny_still_emits_deny() -> None:
    stdout, code = claude_or_codex_wire(
        {
            "permission": "deny",
            "rule_id": "path.protected",
            "agent_message": "blocked",
        }
    )
    assert code == 2
    doc = json.loads(stdout)
    assert doc["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "allow" not in json.dumps(doc).split("permissionDecision")[1][:20]


def test_ask_emits_ask_only_when_requested() -> None:
    stdout, code = claude_or_codex_wire(
        {"permission": "ask", "agent_message": "please confirm"}
    )
    assert code == 0
    doc = json.loads(stdout)
    assert doc["hookSpecificOutput"]["permissionDecision"] == "ask"
