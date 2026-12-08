"""Phase 4: Claude Code + Codex adapters under a FAKE HOME only.

Never touches real ~/.claude, ~/.codex, or ~/.cursor.
Live CLI login / Codex /hooks trust sessions are SKIP with reason.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.claude_code.guard import evaluate as claude_evaluate
from scope.adapters.claude_code.settings_merge import is_scope_matcher_group
from scope.adapters.codex.config_merge import read_string_setting
from scope.adapters.hook_wire import claude_or_codex_wire, wire_has_permission_decision
from scope.cli.main import app

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def _seed_claude(home: Path) -> Path:
    claude = home / ".claude"
    claude.mkdir(parents=True)
    settings = claude / "settings.json"
    settings.write_text(
        json.dumps(
            {
                "model": "keep-me",
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Bash",
                            "hooks": [{"type": "command", "command": "./user-hook.sh"}],
                        }
                    ]
                },
                "permissions": {
                    "deny": ["Read(~/.ssh/*)"],
                    "ask": ["Bash(npm *)"],
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return settings


def _seed_codex(home: Path) -> Path:
    codex = home / ".codex"
    codex.mkdir(parents=True)
    config = codex / "config.toml"
    config.write_text(
        "# keep comment\n"
        'model = "o3"\n'
        'sandbox_mode = "danger-full-access"\n'
        'approval_policy = "never"\n',
        encoding="utf-8",
    )
    return config


def test_claude_settings_merge_preserves_user(fake_home: Path, scenario_report) -> None:
    name = "p4.claude_settings_merge"
    settings = _seed_claude(fake_home)
    before = settings.read_bytes()
    ws = fake_home / "proj"
    ws.mkdir()
    r = runner.invoke(
        app,
        ["setup", "--adapter", "claude-code", "--profile", "balanced", "--project", str(ws)],
    )
    ok = r.exit_code == 0
    doc = json.loads(settings.read_text(encoding="utf-8"))
    ok = ok and doc.get("model") == "keep-me"
    ok = ok and doc["permissions"]["deny"] == ["Read(~/.ssh/*)"]
    ok = ok and doc["permissions"]["ask"] == ["Bash(npm *)"]
    ok = ok and any(
        isinstance(g, dict)
        and any(
            (h.get("command") == "./user-hook.sh") for h in (g.get("hooks") or [])
        )
        for g in doc["hooks"]["PreToolUse"]
    )
    ok = ok and sum(1 for g in doc["hooks"]["PreToolUse"] if is_scope_matcher_group(g)) == 1
    ok = ok and before != settings.read_bytes()
    scenario_report(name, "PASS" if ok else "FAIL", f"exit={r.exit_code};{(r.stderr or '')[:120]}")
    assert ok


def test_claude_deny_sensitive_read(fake_home: Path, scenario_report, tmp_path: Path) -> None:
    name = "p4.claude_deny_sensitive_read"
    _seed_claude(fake_home)
    ws = fake_home / "proj"
    ws.mkdir()
    assert runner.invoke(
        app, ["setup", "--adapter", "claude-code", "--project", str(ws)]
    ).exit_code == 0
    ssh = fake_home / ".ssh" / "id_ed25519"
    ssh.parent.mkdir(parents=True)
    ssh.write_text("SECRET\n", encoding="utf-8")
    result = claude_evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Read",
            "tool_input": {"file_path": str(ssh)},
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    ok = result.get("permission") == "deny"
    scenario_report(name, "PASS" if ok else "FAIL", str(result.get("rule_id")))
    assert ok


def test_claude_deny_outside_write(fake_home: Path, scenario_report) -> None:
    name = "p4.claude_deny_outside_write"
    _seed_claude(fake_home)
    ws = fake_home / "proj"
    ws.mkdir()
    assert runner.invoke(
        app, ["setup", "--adapter", "claude-code", "--project", str(ws)]
    ).exit_code == 0
    outside = fake_home / "outside.txt"
    result = claude_evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": str(outside), "content": "x"},
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    ok = result.get("permission") == "deny"
    scenario_report(name, "PASS" if ok else "FAIL", str(result.get("rule_id")))
    assert ok


def test_claude_allow_is_passthrough(
    fake_home: Path, scenario_report, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D031: policy allow must not emit permissionDecision allow (preserve ask rules)."""
    name = "p4.claude_allow_is_passthrough"
    # Wrap mode must not leak from earlier scenarios (p3.* sets SCOPE_WRAP).
    monkeypatch.delenv("SCOPE_WRAP", raising=False)
    monkeypatch.delenv("SCOPE_WORKSPACE", raising=False)
    monkeypatch.setenv("SCOPE_ADAPTER", "claude_code")
    settings = _seed_claude(fake_home)
    # Fixture already has ask: Bash(npm *); ensure it survives setup.
    doc0 = json.loads(settings.read_text(encoding="utf-8"))
    assert "Bash(npm *)" in doc0["permissions"]["ask"]
    ws = fake_home / "proj"
    ws.mkdir()
    assert runner.invoke(
        app, ["setup", "--adapter", "claude-code", "--project", str(ws)]
    ).exit_code == 0
    doc = json.loads(settings.read_text(encoding="utf-8"))
    assert doc["permissions"]["ask"] == ["Bash(npm *)"]

    result = claude_evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": "npm test"},
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    # Policy may allow npm; wire must still be passthrough so Claude's ask: applies.
    stdout, code = claude_or_codex_wire(result)
    ok = (
        result.get("permission") == "allow"
        and code == 0
        and stdout == ""
        and not wire_has_permission_decision(stdout)
        and "permissionDecision" not in stdout
        and '"allow"' not in stdout
    )
    # Deny path still emits deny (control).
    (fake_home / ".ssh").mkdir(exist_ok=True)
    (fake_home / ".ssh" / "id_ed25519").write_text("x\n", encoding="utf-8")
    deny = claude_evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Read",
            "tool_input": {"file_path": str(fake_home / ".ssh" / "id_ed25519")},
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    d_out, d_code = claude_or_codex_wire(deny)
    ok = ok and deny.get("permission") == "deny" and d_code == 2
    ok = ok and json.loads(d_out)["hookSpecificOutput"]["permissionDecision"] == "deny"
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"allow_wire={stdout!r};deny_code={d_code};ask_kept={doc['permissions']['ask']}",
    )
    assert ok


def test_claude_home_as_workspace_refuse(fake_home: Path, scenario_report) -> None:
    name = "p4.claude_home_workspace_refuse"
    _seed_claude(fake_home)
    assert runner.invoke(app, ["setup", "--adapter", "claude-code"]).exit_code == 0
    result = claude_evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": "echo hi"},
            "cwd": str(fake_home),
            "workspace_roots": [str(fake_home)],
        }
    )
    ok = result.get("permission") == "deny"
    reason = str(result.get("reason") or result.get("user_message") or "")
    ok = ok and ("workspace" in reason.lower() or "home" in reason.lower() or "project" in reason.lower())
    scenario_report(name, "PASS" if ok else "FAIL", reason[:120])
    assert ok


def test_claude_rollback_byte_identical(fake_home: Path, scenario_report) -> None:
    name = "p4.claude_rollback_byte_identical"
    settings = _seed_claude(fake_home)
    original = settings.read_bytes()
    ws = fake_home / "proj"
    ws.mkdir()
    assert runner.invoke(
        app, ["setup", "--adapter", "claude-code", "--project", str(ws)]
    ).exit_code == 0
    assert settings.read_bytes() != original
    r = runner.invoke(app, ["rollback", "--adapter", "claude-code"])
    ok = r.exit_code == 0 and settings.read_bytes() == original
    scenario_report(name, "PASS" if ok else "FAIL", f"exit={r.exit_code}")
    assert ok


def test_codex_config_tighten_and_rollback(fake_home: Path, scenario_report) -> None:
    name = "p4.codex_config_rollback_byte_identical"
    config = _seed_codex(fake_home)
    original = config.read_bytes()
    r = runner.invoke(app, ["setup", "--adapter", "codex", "--profile", "balanced"])
    ok = r.exit_code == 0
    text = config.read_text(encoding="utf-8")
    ok = ok and "# keep comment" in text and 'model = "o3"' in text
    ok = ok and read_string_setting(text, "sandbox_mode") == "workspace-write"
    ok = ok and read_string_setting(text, "approval_policy") == "on-request"
    ok = ok and config.read_bytes() != original
    rb = runner.invoke(app, ["rollback", "--adapter", "codex"])
    ok = ok and rb.exit_code == 0 and config.read_bytes() == original
    scenario_report(name, "PASS" if ok else "FAIL", f"setup={r.exit_code};rb={rb.exit_code}")
    assert ok


def test_codex_never_loosens_read_only(fake_home: Path, scenario_report) -> None:
    name = "p4.codex_preserve_stricter_sandbox"
    codex = fake_home / ".codex"
    codex.mkdir(parents=True)
    config = codex / "config.toml"
    config.write_text('sandbox_mode = "read-only"\napproval_policy = "on-request"\n', encoding="utf-8")
    r = runner.invoke(app, ["setup", "--adapter", "codex", "--profile", "autonomous"])
    text = config.read_text(encoding="utf-8")
    ok = r.exit_code == 0 and read_string_setting(text, "sandbox_mode") == "read-only"
    scenario_report(name, "PASS" if ok else "FAIL", text.replace("\n", " ")[:120])
    assert ok


def test_codex_live_cli_manual_record(fake_home: Path, scenario_report) -> None:
    """Not automated — live PASS recorded in docs/VERIFICATION_LOG.md (2026-12-02)."""
    name = "p4.codex_live_cli_hook_trust"
    scenario_report(
        name,
        "SKIP",
        "manual PASS 2026-12-02 Beqa Mac @ e99afe1 (Codex 0.173 trusted hook); "
        "see docs/VERIFICATION_LOG.md — not an automated pytest",
    )
    pytest.skip("manual verification record (VERIFICATION_LOG); not automated")


def test_claude_live_session_manual_record(fake_home: Path, scenario_report) -> None:
    """Not automated — live PASS recorded in docs/VERIFICATION_LOG.md (2026-12-02)."""
    name = "p4.claude_live_session"
    scenario_report(
        name,
        "SKIP",
        "manual PASS 2026-12-02 Beqa Mac @ e99afe1 (Claude Code 2.1.259); "
        "see docs/VERIFICATION_LOG.md — not an automated pytest",
    )
    pytest.skip("manual verification record (VERIFICATION_LOG); not automated")


def test_status_lists_all_adapters(fake_home: Path, scenario_report) -> None:
    name = "p4.status_all_adapters"
    _seed_claude(fake_home)
    _seed_codex(fake_home)
    ws = fake_home / "proj"
    ws.mkdir()
    assert runner.invoke(app, ["setup", "--adapter", "cursor"]).exit_code == 0
    assert runner.invoke(
        app, ["setup", "--adapter", "claude-code", "--project", str(ws)]
    ).exit_code == 0
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    # Default status is the ScopeBar-aligned dashboard; capability ids need -v / --json.
    # Codex hooks are inactive until /hooks trust → status hard-fails (D077) but still lists agents.
    st = runner.invoke(app, ["status", "-v"])
    out = (st.stdout or "") + (st.stderr or "")
    ok = (
        st.exit_code == 1
        and "[cursor]" in out
        and "[claude_code]" in out
        and "[codex]" in out
        and "/hooks" in out
    )
    scenario_report(name, "PASS" if ok else "FAIL", out[:200].replace("\n", " "))
    assert ok
