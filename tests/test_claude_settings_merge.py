"""Claude settings.json merge — preserve user hooks/keys; never loosen deny/ask."""

from __future__ import annotations

from scope.adapters.claude_code.settings_merge import (
    is_scope_matcher_group,
    merge_settings,
    preserve_permissions,
    strip_scope_hooks,
)


def test_merge_preserves_user_hooks_and_keys() -> None:
    existing = {
        "model": "opus",
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": "./mine.sh"}],
                }
            ],
            "Stop": [{"matcher": "", "hooks": [{"type": "command", "command": "./stop.sh"}]}],
        },
        "permissions": {
            "deny": ["Read(.env*)", "Bash(curl *)"],
            "ask": ["Bash(npm *)"],
            "allow": ["Bash(git *)"],
        },
    }
    merged = merge_settings(existing, guard_command="/tmp/.scope/hooks/run_claude_guard")
    assert merged["model"] == "opus"
    assert merged["permissions"]["deny"] == ["Read(.env*)", "Bash(curl *)"]
    assert merged["permissions"]["ask"] == ["Bash(npm *)"]
    assert merged["permissions"]["allow"] == ["Bash(git *)"]
    assert merged["permissions"]["blockWritesOutsideWorkingDirectories"] is True
    pre = merged["hooks"]["PreToolUse"]
    assert any(
        isinstance(g, dict)
        and any(h.get("command") == "./mine.sh" for h in (g.get("hooks") or []))
        for g in pre
    )
    assert sum(1 for g in pre if is_scope_matcher_group(g)) == 1
    assert merged["hooks"]["Stop"][0]["hooks"][0]["command"] == "./stop.sh"


def test_merge_idempotent() -> None:
    cmd = "/home/x/.scope/hooks/run_claude_guard"
    once = merge_settings(None, guard_command=cmd)
    twice = merge_settings(once, guard_command=cmd)
    groups = twice["hooks"]["PreToolUse"]
    assert sum(1 for g in groups if is_scope_matcher_group(g)) == 1


def test_strip_scope_hooks() -> None:
    doc = merge_settings(
        {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "./keep.sh"}]}]}},
        guard_command="/x/.scope/hooks/run_claude_guard",
    )
    stripped = strip_scope_hooks(doc)
    assert stripped is not None
    assert all(not is_scope_matcher_group(g) for g in stripped["hooks"]["PreToolUse"])


def test_preserve_permissions_never_drops_deny() -> None:
    existing = {"permissions": {"deny": ["Read(~/.ssh/*)"], "ask": ["Edit(*)"]}}
    perms = preserve_permissions(existing)
    assert perms["deny"] == ["Read(~/.ssh/*)"]
    assert perms["ask"] == ["Edit(*)"]


def test_matcher_includes_webfetch_websearch() -> None:
    from scope.adapters.claude_code.settings_merge import SCOPE_MATCHER

    assert "WebFetch" in SCOPE_MATCHER
    assert "WebSearch" in SCOPE_MATCHER


def test_webfetch_normalizes_to_network_deny(tmp_path, monkeypatch) -> None:
    from scope.adapters.claude_code.guard import evaluate

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("HOME", str(home))
    result = evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "WebFetch",
            "tool_input": {"url": "https://example.com"},
            "cwd": str(ws),
        }
    )
    assert result.get("permission") == "deny"
    assert result.get("rule_id") == "net.default_deny"
