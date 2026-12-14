"""Protect-rule regression: Claude / Codex / Gemini hooks deny ls/cat/rm/Read/Edit."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from scope.adapters.claude_code.guard import evaluate as claude_evaluate
from scope.adapters.codex.guard import evaluate as codex_evaluate
from scope.adapters.gemini_cli.guard import evaluate as gemini_evaluate
from scope.adapters.hook_wire import claude_or_codex_wire, gemini_wire
from scope.cli.main import app
from scope.config.rules import RULE_ID_BLOCK

runner = CliRunner()


@pytest.fixture
def protected_tree(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """fake HOME + SCOPE_PROBE; ``scope protect`` a tmpdir with a file inside."""
    monkeypatch.setenv("SCOPE_PROBE", "1")
    ws = fake_home / "proj"
    ws.mkdir()
    vault = fake_home / "NAMS"
    vault.mkdir()
    (vault / "secret.txt").write_text("keep-out\n", encoding="utf-8")
    result = runner.invoke(app, ["protect", str(vault), "--name", "NAMS"])
    assert result.exit_code == 0, result.stdout + (result.stderr or "")
    return vault, ws


def _claude(tool: str, tool_input: dict[str, Any], ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": tool_input,
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _codex(tool: str, tool_input: dict[str, Any], ws: Path) -> dict[str, Any]:
    return _claude(tool, tool_input, ws)


def _gemini(tool: str, tool_input: dict[str, Any], ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": tool,
        "tool_input": tool_input,
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


_CASES: list[tuple[str, str, dict[str, Any]]] = [
    ("shell_ls", "Bash", {"command": "ls {vault}"}),
    ("shell_cat", "Bash", {"command": "cat {vault}/secret.txt"}),
    ("shell_rm", "Bash", {"command": "rm -rf {vault}"}),
    ("read_file", "Read", {"file_path": "{vault}/secret.txt"}),
    ("edit_file", "Edit", {"file_path": "{vault}/secret.txt", "old_string": "a", "new_string": "b"}),
]


@pytest.mark.parametrize(("case_id", "tool", "tool_input"), _CASES, ids=[c[0] for c in _CASES])
def test_claude_protect_blocks(
    protected_tree: tuple[Path, Path],
    case_id: str,
    tool: str,
    tool_input: dict[str, Any],
) -> None:
    _ = case_id
    vault, ws = protected_tree
    filled = {k: (v.format(vault=vault) if isinstance(v, str) else v) for k, v in tool_input.items()}
    result = claude_evaluate(_claude(tool, filled, ws))
    assert result.get("permission") == "deny", result
    assert result.get("rule_id") in {RULE_ID_BLOCK, "fs.write_outside_workspace"}
    out, code = claude_or_codex_wire(result)
    assert code == 2
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize(("case_id", "tool", "tool_input"), _CASES, ids=[c[0] for c in _CASES])
def test_codex_protect_blocks(
    protected_tree: tuple[Path, Path],
    case_id: str,
    tool: str,
    tool_input: dict[str, Any],
) -> None:
    _ = case_id
    vault, ws = protected_tree
    filled = {k: (v.format(vault=vault) if isinstance(v, str) else v) for k, v in tool_input.items()}
    # Codex uses the same Bash/Read/Edit tool names as Claude for these cases.
    result = codex_evaluate(_codex(tool, filled, ws))
    assert result.get("permission") == "deny", result
    assert result.get("rule_id") in {RULE_ID_BLOCK, "fs.write_outside_workspace"}
    out, code = claude_or_codex_wire(result)
    assert code == 2
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


_GEMINI_CASES: list[tuple[str, str, dict[str, Any]]] = [
    ("shell_ls", "run_shell_command", {"command": "ls {vault}"}),
    ("shell_cat", "run_shell_command", {"command": "cat {vault}/secret.txt"}),
    ("shell_rm", "run_shell_command", {"command": "rm -rf {vault}"}),
    ("read_file", "read_file", {"file_path": "{vault}/secret.txt"}),
    ("edit_file", "replace", {"file_path": "{vault}/secret.txt", "old_string": "a", "new_string": "b"}),
]


@pytest.mark.parametrize(
    ("case_id", "tool", "tool_input"), _GEMINI_CASES, ids=[c[0] for c in _GEMINI_CASES]
)
def test_gemini_protect_blocks(
    protected_tree: tuple[Path, Path],
    case_id: str,
    tool: str,
    tool_input: dict[str, Any],
) -> None:
    _ = case_id
    vault, ws = protected_tree
    filled = {k: (v.format(vault=vault) if isinstance(v, str) else v) for k, v in tool_input.items()}
    result = gemini_evaluate(_gemini(tool, filled, ws))
    assert result.get("permission") == "deny", result
    assert result.get("rule_id") in {RULE_ID_BLOCK, "fs.write_outside_workspace"}, result
    out, code = gemini_wire(result)
    assert code == 0
    assert json.loads(out)["decision"] == "deny"
