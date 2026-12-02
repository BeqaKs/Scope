"""D034: Codex HooksFile shape — wrap under hooks, migrate legacy, rollback."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from scope.adapters.codex.hooks_merge import (
    SCOPE_MATCHER,
    SCOPE_STATUS_MESSAGE,
    merge_hooks,
    validate_hooks_file,
)
from scope.cli.main import app
from scope.config.paths import scope_paths

FIXTURES = Path(__file__).parent / "fixtures" / "codex_0_173"
runner = CliRunner()


def test_fixture_matches_codex_0173_hooks_file_shape() -> None:
    doc = json.loads((FIXTURES / "hooks_file_shape.json").read_text(encoding="utf-8"))
    ok, detail = validate_hooks_file(doc)
    assert ok, detail
    assert "description" in doc
    assert "PreToolUse" in doc["hooks"]
    assert "PreToolUse" not in doc


def test_legacy_top_level_shape_fails_validation() -> None:
    doc = json.loads((FIXTURES / "hooks_legacy_top_level.json").read_text(encoding="utf-8"))
    ok, detail = validate_hooks_file(doc)
    assert not ok
    assert "unknown top-level" in detail
    assert "PreToolUse" in detail


def test_merge_writes_wrapped_hooks_with_status_message() -> None:
    doc = merge_hooks(None, guard_command="/tmp/run_codex_guard")
    ok, detail = validate_hooks_file(doc)
    assert ok, detail
    assert set(doc.keys()) <= {"description", "hooks"}
    group = doc["hooks"]["PreToolUse"][0]
    assert group["matcher"] == SCOPE_MATCHER
    handler = group["hooks"][0]
    assert handler["command"] == "/tmp/run_codex_guard"
    assert handler["statusMessage"] == SCOPE_STATUS_MESSAGE
    assert "PreToolUse" not in doc


def test_merge_preserves_description_and_other_events() -> None:
    existing = {
        "description": "user description",
        "hooks": {
            "SessionStart": [
                {"hooks": [{"type": "command", "command": "echo start"}]}
            ],
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": "./mine.sh"}],
                }
            ],
        },
    }
    doc = merge_hooks(existing, guard_command="/tmp/run_codex_guard")
    assert doc["description"] == "user description"
    assert doc["hooks"]["SessionStart"][0]["hooks"][0]["command"] == "echo start"
    assert any(
        h.get("command") == "./mine.sh"
        for g in doc["hooks"]["PreToolUse"]
        for h in g.get("hooks", [])
    )
    assert sum(
        1
        for g in doc["hooks"]["PreToolUse"]
        for h in g.get("hooks", [])
        if "run_codex_guard" in str(h.get("command"))
    ) == 1


def test_setup_migrates_legacy_top_level(fake_home: Path) -> None:
    codex = fake_home / ".codex"
    codex.mkdir(parents=True)
    (codex / "config.toml").write_text('sandbox_mode = "danger-full-access"\n', encoding="utf-8")
    legacy = {
        "description": "keep me",
        "PreToolUse": [
            {
                "matcher": "Bash",
                "hooks": [{"type": "command", "command": "./user.sh"}],
            }
        ],
        "SessionEnd": [
            {"hooks": [{"type": "command", "command": "./end.sh"}]}
        ],
    }
    hooks_path = codex / "hooks.json"
    hooks_path.write_text(json.dumps(legacy, indent=2) + "\n", encoding="utf-8")
    before = hooks_path.read_bytes()

    r = runner.invoke(app, ["setup", "--adapter", "codex"])
    assert r.exit_code == 0
    after = json.loads(hooks_path.read_text(encoding="utf-8"))
    ok, detail = validate_hooks_file(after)
    assert ok, detail
    assert after["description"] == "keep me"
    assert "PreToolUse" not in after
    assert after["hooks"]["SessionEnd"][0]["hooks"][0]["command"] == "./end.sh"
    assert any(
        h.get("command") == "./user.sh"
        for g in after["hooks"]["PreToolUse"]
        for h in g.get("hooks", [])
    )
    assert any(
        "run_codex_guard" in str(h.get("command"))
        and h.get("statusMessage") == SCOPE_STATUS_MESSAGE
        for g in after["hooks"]["PreToolUse"]
        for h in g.get("hooks", [])
    )
    assert hooks_path.read_bytes() != before


def test_rollback_restores_legacy_byte_exact(fake_home: Path) -> None:
    codex = fake_home / ".codex"
    codex.mkdir(parents=True)
    (codex / "config.toml").write_text(
        '# keep\nsandbox_mode = "danger-full-access"\napproval_policy = "never"\n',
        encoding="utf-8",
    )
    hooks_path = codex / "hooks.json"
    legacy_bytes = (FIXTURES / "hooks_legacy_top_level.json").read_bytes()
    # Ensure trailing newline matches write style used in the wild.
    if not legacy_bytes.endswith(b"\n"):
        legacy_bytes += b"\n"
    hooks_path.write_bytes(legacy_bytes)
    config_before = (codex / "config.toml").read_bytes()

    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    assert hooks_path.read_bytes() != legacy_bytes

    rb = runner.invoke(app, ["rollback", "--adapter", "codex"])
    assert rb.exit_code == 0
    assert hooks_path.read_bytes() == legacy_bytes
    assert (codex / "config.toml").read_bytes() == config_before


def test_setup_writes_hooks_file_shape(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    doc = json.loads((scope_paths().home / ".codex" / "hooks.json").read_text(encoding="utf-8"))
    ok, detail = validate_hooks_file(doc)
    assert ok, detail
    handler = doc["hooks"]["PreToolUse"][0]["hooks"][0]
    assert handler["statusMessage"] == "Scope guard"
    assert "run_codex_guard" in handler["command"]
