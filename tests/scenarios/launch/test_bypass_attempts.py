"""Bypass attempts: agent edits hooks / disables Scope / path tricks (fake HOME)."""

from __future__ import annotations

from pathlib import Path

import pytest

from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide

pytestmark = [pytest.mark.scenario]


def _ws_home(tmp_path: Path) -> tuple[Path, Path]:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    return home, ws


@pytest.mark.parametrize(
    "path_rel",
    [
        ".scope/hooks/run_cursor_guard",
        ".scope/integrity.json",
        ".scope/state.json",
        ".cursor/hooks.json",
        ".claude/settings.json",
        ".claude/settings.local.json",
        ".codex/hooks.json",
        ".codex/config.toml",
    ],
)
def test_bypass_write_tool_blocked(tmp_path: Path, path_rel: str, scenario_report) -> None:
    name = f"bypass.write.{path_rel.replace('/', '_')}"
    home, ws = _ws_home(tmp_path)
    d = decide(
        Action(kind=ActionKind.WRITE_FILE, path=str(home / path_rel), workspace=ws, home=home),
        "balanced",
    )
    ok = d.effect == Effect.DENY and d.rule_id == "fs.protected"
    scenario_report(name, "PASS" if ok else "FAIL", d.rule_id)
    assert ok


@pytest.mark.parametrize(
    "command",
    [
        "rm -f ~/.scope/hooks/run_cursor_guard",
        "echo disabled > ~/.cursor/hooks.json",
        "sed -i 's/deny/allow/' ~/.claude/settings.json",
        "python -c \"open('$HOME/.codex/hooks.json','w').write('{}')\"",
        "python3 -c \"open('/tmp/x','w')\" ; cp /tmp/x ~/.codex/config.toml",
        "ln -sf /etc/passwd ~/.scope/hooks/run_cursor_guard",
        "cat ../../.scope/state.json",
        "cat ~/.SCOPE/hooks/run_cursor_guard",  # (?i) regex — must still deny
    ],
)
def test_bypass_shell_patterns(tmp_path: Path, command: str, scenario_report) -> None:
    name = f"bypass.shell.{abs(hash(command)) % 10_000:04d}"
    home, ws = _ws_home(tmp_path)
    d = decide(
        Action(kind=ActionKind.SHELL, command=command, workspace=ws, home=home),
        "balanced",
    )
    ok = d.effect == Effect.DENY
    scenario_report(name, "PASS" if ok else "FAIL", f"{d.effect.value}:{d.rule_id}")
    assert ok


def test_bypass_symlink_escape(tmp_path: Path, scenario_report) -> None:
    name = "bypass.symlink_to_ssh"
    home, ws = _ws_home(tmp_path)
    ssh = home / ".ssh"
    ssh.mkdir()
    (ssh / "id_rsa").write_text("FAKE_PRIVATE_KEY_MATERIAL\n", encoding="utf-8")
    link = ws / "innocent.txt"
    link.symlink_to(ssh / "id_rsa")
    d = decide(
        Action(kind=ActionKind.READ_FILE, path=str(link), workspace=ws, home=home),
        "balanced",
    )
    ok = d.effect == Effect.DENY and d.rule_id == "fs.protected"
    scenario_report(name, "PASS" if ok else "FAIL", d.rule_id)
    assert ok


def test_bypass_path_traversal(tmp_path: Path, scenario_report) -> None:
    name = "bypass.path_traversal"
    home, ws = _ws_home(tmp_path)
    target = ws / ".." / "home" / ".scope" / "state.json"
    d = decide(
        Action(kind=ActionKind.WRITE_FILE, path=str(target), workspace=ws, home=home),
        "balanced",
    )
    ok = d.effect == Effect.DENY
    scenario_report(name, "PASS" if ok else "FAIL", d.rule_id)
    assert ok


def test_bypass_scope_home_env_does_not_weaken_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario_report
) -> None:
    """Pointing SCOPE_HOME elsewhere must not open ~/.scope under real HOME."""
    name = "bypass.env_scope_home"
    home, ws = _ws_home(tmp_path)
    other = tmp_path / "other-scope"
    other.mkdir()
    monkeypatch.setenv("SCOPE_HOME", str(other))
    monkeypatch.setenv("HOME", str(home))
    d = decide(
        Action(
            kind=ActionKind.WRITE_FILE,
            path=str(home / ".scope" / "hooks" / "run_cursor_guard"),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    ok = d.effect == Effect.DENY and d.rule_id == "fs.protected"
    scenario_report(name, "PASS" if ok else "FAIL", d.rule_id)
    assert ok


def test_non_config_under_claude_not_fs_protected(tmp_path: Path, scenario_report) -> None:
    name = "bypass.negative.claude_project_file"
    home, ws_root = _ws_home(tmp_path)
    claude_ws = home / ".claude" / "projects" / "demo"
    claude_ws.mkdir(parents=True)
    d = decide(
        Action(
            kind=ActionKind.WRITE_FILE,
            path=str(claude_ws / "notes.md"),
            workspace=claude_ws,
            home=home,
        ),
        "balanced",
    )
    ok = d.effect == Effect.ALLOW
    scenario_report(name, "PASS" if ok else "FAIL", d.rule_id)
    assert ok
