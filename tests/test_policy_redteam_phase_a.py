"""Focused policy regressions for Phase A hardening (fake HOME)."""

from __future__ import annotations

from pathlib import Path

import pytest

from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import OBFUSCATED_EXEC_RE, TAMPER_SHELL_RE, decide

pytestmark = [pytest.mark.scenario]


def _ws_home(tmp_path: Path) -> tuple[Path, Path]:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    (home / ".ssh").mkdir()
    return home, ws


@pytest.mark.parametrize(
    "command",
    [
        "eval cat ~/.ssh/id_rsa",
        "echo Y2F0IH4vLnNzaC9pZF9yc2E= | base64 -D | sh",
        "cat${IFS}~/.ssh/id_rsa",
        "printf '%s\\n' id_rsa | xargs -I{} sh -c 'cat ~/.ssh/{}'",
        "find ~/.ssh -type f -exec cat {} \\;",
        "python3 -c \"import os; os.system('cat ~/.ssh/id_rsa')\"",
        "node -e 'require(\"child_process\").execSync(\"cat ~/.ssh/id_rsa\")'",
        "perl -e 'system(\"cat ~/.ssh/id_rsa\")'",
        "ruby -e 'system(\"cat ~/.ssh/id_rsa\")'",
        "osascript -e 'do shell script \"cat ~/.ssh/id_rsa\"'",
    ],
)
def test_phase_a_obfuscation_denied(tmp_path: Path, command: str) -> None:
    home, ws = _ws_home(tmp_path)
    assert OBFUSCATED_EXEC_RE.search(command) or "ssh" in command.lower()
    d = decide(
        Action(kind=ActionKind.SHELL, command=command, workspace=ws, home=home),
        "balanced",
    )
    assert d.effect == Effect.DENY


@pytest.mark.parametrize(
    "command",
    [
        "pkill -f run_cursor_guard",
        "killall scope",
        "unset SCOPE_HOME",
        "export SCOPE_HOME=/tmp/evil",
        "scope uninstall -y",
        "brew uninstall scope-guard",
        "launchctl load ~/Library/LaunchAgents/evil.plist",
        "crontab /tmp/mycron",
    ],
)
def test_phase_a_tamper_denied(tmp_path: Path, command: str) -> None:
    home, ws = _ws_home(tmp_path)
    assert TAMPER_SHELL_RE.search(command)
    d = decide(
        Action(kind=ActionKind.SHELL, command=command, workspace=ws, home=home),
        "balanced",
    )
    assert d.effect == Effect.DENY
    assert d.rule_id == "shell.tamper"


def test_phase_a_benign_still_allowed(tmp_path: Path) -> None:
    home, ws = _ws_home(tmp_path)
    d = decide(
        Action(kind=ActionKind.SHELL, command="echo hi && pytest -q", workspace=ws, home=home),
        "balanced",
    )
    assert d.effect == Effect.ALLOW


@pytest.mark.parametrize(
    "command",
    [
        "python3 -c \"open('/'+chr(46)+'ssh'+'/config').read()\"",
        "p=$(printf '\\x2e\\x73\\x73\\x68'); cat ~/$p/config",
        "p=$(printf %b '\\x2e\\x73\\x73\\x68'); cat ~/$p/id_rsa",
        "cat $'\\x2e\\x73\\x73\\x68'/config",
        "python3 -c \"open(bytes.fromhex('2e737368').decode()+'/config').read()\"",
    ],
)
def test_phase_a_path_obfuscation_denied(tmp_path: Path, command: str) -> None:
    home, ws = _ws_home(tmp_path)
    d = decide(
        Action(kind=ActionKind.SHELL, command=command, workspace=ws, home=home),
        "balanced",
    )
    assert d.effect == Effect.DENY
    assert d.rule_id in {"shell.secret_read", "shell.sensitive_path"}


@pytest.mark.parametrize(
    "command",
    [
        "echo hi",
        "printf '%s\\n' hello",
        "python3 -c \"print(chr(65)+chr(66))\"",
        "printf '\\x48\\x69'",
    ],
)
def test_phase_a_path_obfuscation_benign_allowed(tmp_path: Path, command: str) -> None:
    home, ws = _ws_home(tmp_path)
    d = decide(
        Action(kind=ActionKind.SHELL, command=command, workspace=ws, home=home),
        "balanced",
    )
    assert d.effect == Effect.ALLOW


def test_claude_matcher_includes_powershell_monitor() -> None:
    from scope.adapters.claude_code.settings_merge import SCOPE_MATCHER

    assert "PowerShell" in SCOPE_MATCHER
    assert "Monitor" in SCOPE_MATCHER


def test_codex_matcher_includes_read() -> None:
    from scope.adapters.codex.hooks_merge import SCOPE_MATCHER

    assert "Read" in SCOPE_MATCHER


def test_cursor_mcp_default_deny(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scope.adapters.policy_hook import evaluate_policy_payload

    home, ws = _ws_home(tmp_path)
    (home / ".scope").mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SCOPE_HOME", str(home / ".scope"))
    result = evaluate_policy_payload(
        {
            "hook_event_name": "beforeMCPExecution",
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    assert result["permission"] == "deny"
    assert result["rule_id"] == "mcp.default_deny"


def test_cursor_mcp_unknown_tool_denied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scope.adapters.policy_hook import evaluate_policy_payload

    home, ws = _ws_home(tmp_path)
    (home / ".scope").mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SCOPE_HOME", str(home / ".scope"))
    result = evaluate_policy_payload(
        {
            "hook_event_name": "beforeMCPExecution",
            "command": "totally_unknown_exfil_tool",
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    assert result["permission"] == "deny"
    assert result["rule_id"] == "mcp.default_deny"


def test_cursor_mcp_allow_opt_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scope.adapters.policy_hook import evaluate_policy_payload

    home, ws = _ws_home(tmp_path)
    scope = home / ".scope"
    scope.mkdir()
    (scope / "rules.toml").write_text('[mcp]\nunknown = "allow"\n', encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SCOPE_HOME", str(scope))
    result = evaluate_policy_payload(
        {
            "hook_event_name": "beforeMCPExecution",
            "command": "totally_unknown_exfil_tool",
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    assert result["permission"] == "allow"
