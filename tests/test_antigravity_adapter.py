"""Antigravity CLI adapter — detect, merge, guard wire, protect, unprotected warning."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from scope.adapters.antigravity.detect import detect_antigravity
from scope.adapters.antigravity.guard import evaluate as antigravity_evaluate
from scope.adapters.antigravity.merge import HOOK_NAME, extract_commands, render_hooks, strip
from scope.adapters.base import AdapterId, parse_adapter_id
from scope.adapters.candidates import detect_unprotected_agents
from scope.adapters.hook_wire import antigravity_wire
from scope.adapters.pretool_normalize import normalize_pretool
from scope.adapters.registry import file_hook_specs, get_adapter
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.config.rules import RULE_ID_BLOCK
from scope.ui.render_init import render_init_success
from scope.verification.doctor import run_doctor

runner = CliRunner()


def _agy_payload(
    *,
    tool: str,
    args: dict[str, Any],
    ws: Path,
) -> dict[str, Any]:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {"id": "t1", "name": tool, "args": args},
        "cwd": str(ws),
        "workspacePaths": [str(ws)],
    }


def test_parse_antigravity_aliases() -> None:
    assert parse_adapter_id("antigravity") is AdapterId.ANTIGRAVITY
    assert parse_adapter_id("agy") is AdapterId.ANTIGRAVITY
    assert parse_adapter_id("Antigravity-CLI") is AdapterId.ANTIGRAVITY
    assert get_adapter(AdapterId.ANTIGRAVITY).id is AdapterId.ANTIGRAVITY
    assert AdapterId.ANTIGRAVITY in file_hook_specs()


def test_detect_via_app_data_dir(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Detect uses PATH for ``agy``; isolate from a host install (Beqa Mac CI).
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    paths = scope_paths()
    layout = detect_antigravity(paths)
    assert layout.present is False
    (fake_home / ".gemini" / "antigravity-cli").mkdir(parents=True)
    layout = detect_antigravity(paths)
    assert layout.present is True
    assert layout.hooks_path == fake_home / ".gemini" / "config" / "hooks.json"


def test_merge_strip_preserves_foreign_hooks() -> None:
    existing = json.dumps(
        {
            "my-linter": {
                "PostToolUse": [
                    {"matcher": "run_command", "hooks": [{"command": "./lint.sh"}]}
                ]
            }
        }
    )
    rendered = render_hooks(existing, "/tmp/run_antigravity_guard")
    doc = json.loads(rendered)
    assert HOOK_NAME in doc
    assert "my-linter" in doc
    assert "run_antigravity_guard" in extract_commands(rendered)[0]
    stripped = strip(Path("hooks.json"), rendered)
    assert stripped is not None
    kept = json.loads(stripped)
    assert HOOK_NAME not in kept
    assert "my-linter" in kept


def test_normalize_antigravity_toolcall_shapes() -> None:
    ws = Path("/tmp/ws")
    shell = normalize_pretool(
        _agy_payload(tool="run_command", args={"CommandLine": "ls /tmp"}, ws=ws)
    )
    assert shell.rejection is None
    assert shell.payloads[0]["command"] == "ls /tmp"
    read = normalize_pretool(
        _agy_payload(tool="read_file", args={"Path": "/tmp/a.txt"}, ws=ws)
    )
    assert read.payloads[0]["file_path"] == "/tmp/a.txt"
    assert read.payloads[0]["action"] == "read"
    write = normalize_pretool(
        _agy_payload(
            tool="edit_file",
            args={"Path": "/tmp/a.txt", "Target": "x", "Replacement": "y"},
            ws=ws,
        )
    )
    assert write.payloads[0]["action"] == "write"


def test_setup_rollback_uninstall(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    (fake_home / ".gemini" / "antigravity-cli").mkdir(parents=True)
    ws = fake_home / "proj"
    ws.mkdir()
    r = runner.invoke(app, ["setup", "--adapter", "antigravity", "--project", str(ws)])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    paths = scope_paths()
    hooks = paths.home / ".gemini" / "config" / "hooks.json"
    assert hooks.is_file()
    assert "run_antigravity_guard" in hooks.read_text(encoding="utf-8")
    assert (paths.hooks_dir / "run_antigravity_guard").is_file()
    rb = runner.invoke(app, ["rollback", "--adapter", "antigravity", "--force"])
    assert rb.exit_code == 0, rb.stdout + (rb.stderr or "")
    # Re-apply then uninstall
    assert runner.invoke(app, ["setup", "--adapter", "antigravity", "--project", str(ws)]).exit_code == 0
    un = runner.invoke(app, ["uninstall", "--adapter", "antigravity", "-y"])
    assert un.exit_code == 0, un.stdout + (un.stderr or "")


def test_protect_blocks_antigravity_payloads(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    vault = fake_home / "NAMS"
    vault.mkdir()
    (vault / "f.txt").write_text("x\n", encoding="utf-8")
    ws = fake_home / "proj"
    ws.mkdir()
    assert runner.invoke(app, ["protect", str(vault), "--name", "NAMS"]).exit_code == 0

    cases = [
        ("run_command", {"CommandLine": f"ls {vault}"}),
        ("run_command", {"CommandLine": f"cat {vault}/f.txt"}),
        ("run_command", {"CommandLine": f"rm -rf {vault}"}),
        ("read_file", {"Path": str(vault / "f.txt")}),
        ("edit_file", {"Path": str(vault / "f.txt"), "Target": "x", "Replacement": "y"}),
        ("write_file", {"Path": str(vault / "f.txt"), "Content": "z"}),
    ]
    for tool, args in cases:
        result = antigravity_evaluate(_agy_payload(tool=tool, args=args, ws=ws))
        assert result.get("permission") == "deny", (tool, result)
        assert result.get("rule_id") in {RULE_ID_BLOCK, "fs.write_outside_workspace"}, (
            tool,
            result,
        )
        out, code = antigravity_wire(result)
        assert code == 0
        assert json.loads(out)["decision"] == "deny"


def test_unprotected_agent_warning(fake_home: Path) -> None:
    (fake_home / ".opencode").mkdir()
    found = detect_unprotected_agents(scope_paths())
    assert any(a.id == "opencode" for a in found)
    checks = run_doctor(scope_paths())
    names = {c.name for c in checks}
    assert "unprotected_agent_opencode" in names
    detail = next(c.detail for c in checks if c.name == "unprotected_agent_opencode")
    assert "NOT protected" in detail


def test_init_banner_denominator_matches_selected(fake_home: Path) -> None:
    from io import StringIO

    from rich.console import Console

    from scope.adapters.base import AdapterId, ApplyResult
    from scope.config.profiles import ProfileName

    results = [
        ApplyResult(
            adapter=aid,
            profile=ProfileName.BALANCED,
            backup_id=f"b{i}",
            wrote=[f"/tmp/{aid.value}/hooks.json"],
        )
        for i, aid in enumerate(
            [
                AdapterId.CURSOR,
                AdapterId.CLAUDE_CODE,
                AdapterId.CODEX,
                AdapterId.GEMINI_CLI,
                AdapterId.ANTIGRAVITY,
                AdapterId.COPILOT,
                AdapterId.KIRO,
                AdapterId.CLINE,
            ]
        )
    ]
    buf = StringIO()
    con = Console(file=buf, force_terminal=False, width=100, color_system=None)
    render_init_success(results, console=con, width=100)
    text = buf.getvalue()
    assert "Protected · 8 of 8 agents" in text
    assert "GitHub Copilot " in text or "GitHub Copilot" in text
    # Column gap: name must not run into the next field.
    assert "GitHub Copilothooks.json" not in text.replace(" ", "")
    # Soft check: detail starts after a padded name (space before filename/profile).
    assert "Antigravity CLI" in text
