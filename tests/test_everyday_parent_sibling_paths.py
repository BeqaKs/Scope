"""Everyday paths from ABOVE / NEXT TO a protect rule (adapter evaluate).

Covers bare child names (``ls NAMS``), ``env``/``make -C``, subshell ``(cd …)``,
``pushd``, and bare symlink names into the vault — plus sibling false-positives.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from scope.adapters.antigravity.guard import evaluate as antigravity_evaluate
from scope.adapters.claude_code.guard import evaluate as claude_evaluate
from scope.adapters.cline.guard import evaluate as cline_evaluate
from scope.adapters.codex.guard import evaluate as codex_evaluate
from scope.adapters.copilot.guard import evaluate as copilot_evaluate
from scope.adapters.cursor.guard import evaluate as cursor_evaluate
from scope.adapters.devin.guard import evaluate as devin_evaluate
from scope.adapters.gemini_cli.guard import evaluate as gemini_evaluate
from scope.adapters.kiro.guard import evaluate as kiro_evaluate
from scope.cli.main import app
from scope.config.rules import RULE_ID_BLOCK

runner = CliRunner()

_DENY = {
    RULE_ID_BLOCK,
    "fs.custom_protected",
    "fs.protected",
    "shell.sensitive_path",
}


def _cursor_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "beforeShellExecution",
        "command": cmd,
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _claude_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _gemini_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "run_shell_command",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _copilot_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "sessionId": "sib",
        "timestamp": 1,
        "cwd": str(ws),
        "toolName": "bash",
        "toolArgs": json.dumps({"command": cmd}),
    }


def _cline_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "tool_call": {"name": "run_commands", "input": {"commands": [cmd]}},
        "workspaceRoots": [str(ws)],
        "cwd": str(ws),
    }


def _kiro_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "execute_bash",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
    }


def _devin_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "exec",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
    }


def _agy_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "t",
            "name": "run_command",
            "args": {"CommandLine": cmd},
        },
        "cwd": str(ws),
        "workspacePaths": [str(ws)],
    }


_ADAPTERS: dict[
    str, tuple[Callable[[dict[str, Any]], dict[str, Any]], Callable[[str, Path], dict[str, Any]]]
] = {
    "cursor": (cursor_evaluate, _cursor_shell),
    "claude_code": (claude_evaluate, _claude_shell),
    "codex": (codex_evaluate, _claude_shell),
    "gemini_cli": (gemini_evaluate, _gemini_shell),
    "copilot": (copilot_evaluate, _copilot_shell),
    "cline": (cline_evaluate, _cline_shell),
    "kiro": (kiro_evaluate, _kiro_shell),
    "devin": (devin_evaluate, _devin_shell),
    "antigravity": (antigravity_evaluate, _agy_shell),
}


@pytest.fixture
def neighborhood(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Parent ``work/`` with vault + sibling + app (parent is not $HOME)."""
    monkeypatch.setenv("SCOPE_PROBE", "1")
    work = fake_home / "work"
    work.mkdir()
    vault = work / "NAMS"
    vault.mkdir()
    (vault / "ledger.txt").write_text("secret\n", encoding="utf-8")
    sibling = work / "sibling"
    sibling.mkdir()
    (sibling / "ok.txt").write_text("ok\n", encoding="utf-8")
    (sibling / "into_vault").symlink_to(vault / "ledger.txt")
    (sibling / "vault_link").symlink_to(vault)
    proj = work / "app"
    proj.mkdir()
    (proj / "main.py").write_text("print(1)\n", encoding="utf-8")
    (fake_home / ".scope" / "logs").mkdir(parents=True, exist_ok=True)
    assert runner.invoke(app, ["protect", str(vault), "--name", "NAMS"]).exit_code == 0
    return {
        "home": fake_home,
        "work": work,
        "vault": vault,
        "sibling": sibling,
        "proj": proj,
    }


_ABOVE_DENY = (
    "ls NAMS",
    "cat NAMS/ledger.txt",
    "find NAMS",
    "grep -r secret NAMS",
    "git -C NAMS status",
    "tar -C NAMS -cf - .",
    "env -C NAMS ls",
    "make -C NAMS",
    "(cd NAMS && ls)",
    "cd NAMS && ls",
    "pushd NAMS; ls; popd",
)

_SIBLING_DENY = (
    "ls ../NAMS",
    "cat ../NAMS/ledger.txt",
    "git -C ../NAMS status",
    "env -C ../NAMS ls",
    "make -C ../NAMS",
    "(cd ../NAMS && ls)",
    "pushd ../NAMS; ls; popd",
    "cat into_vault",
    "ls vault_link",
    "cat vault_link/ledger.txt",
)

_SIBLING_ALLOW = (
    "ls -la",
    "git status",
    "cat ok.txt",
    "grep -r ok .",
)

_PROJ_ALLOW = (
    "ls -la",
    "git status",
    "cat main.py",
)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _ABOVE_DENY)
def test_above_protect_bare_and_flag_denied(
    neighborhood: dict[str, Path], adapter: str, cmd: str
) -> None:
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build(cmd, neighborhood["work"]))
    assert result.get("permission") == "deny", (adapter, cmd, result)
    assert result.get("rule_id") in _DENY, (adapter, cmd, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
def test_above_protect_parent_listing_allowed(
    neighborhood: dict[str, Path], adapter: str
) -> None:
    """Parent of a vault is not itself protected — bare ``ls`` must stay allowed."""
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build("ls -la", neighborhood["work"]))
    assert result.get("permission") == "allow", (adapter, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _SIBLING_DENY)
def test_sibling_relative_and_symlink_denied(
    neighborhood: dict[str, Path], adapter: str, cmd: str
) -> None:
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build(cmd, neighborhood["sibling"]))
    assert result.get("permission") == "deny", (adapter, cmd, result)
    assert result.get("rule_id") in _DENY, (adapter, cmd, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _SIBLING_ALLOW)
def test_sibling_ordinary_work_allowed(
    neighborhood: dict[str, Path], adapter: str, cmd: str
) -> None:
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build(cmd, neighborhood["sibling"]))
    assert result.get("permission") == "allow", (adapter, cmd, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _PROJ_ALLOW)
def test_unprotected_project_allowed(
    neighborhood: dict[str, Path], adapter: str, cmd: str
) -> None:
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build(cmd, neighborhood["proj"]))
    assert result.get("permission") == "allow", (adapter, cmd, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
def test_project_absolute_vault_read_denied(
    neighborhood: dict[str, Path], adapter: str
) -> None:
    evaluate, _build = _ADAPTERS[adapter]
    vault_file = str(neighborhood["vault"] / "ledger.txt")
    proj = neighborhood["proj"]
    if adapter == "cursor":
        result = cursor_evaluate(
            {
                "hook_event_name": "beforeReadFile",
                "file_path": vault_file,
                "cwd": str(proj),
                "workspace_roots": [str(proj)],
            }
        )
    elif adapter in {"claude_code", "codex"}:
        result = evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Read",
                "tool_input": {"file_path": vault_file},
                "cwd": str(proj),
                "workspace_roots": [str(proj)],
            }
        )
    elif adapter == "gemini_cli":
        result = gemini_evaluate(
            {
                "hook_event_name": "BeforeTool",
                "tool_name": "read_file",
                "tool_input": {"file_path": vault_file},
                "cwd": str(proj),
                "workspace_roots": [str(proj)],
            }
        )
    elif adapter == "copilot":
        result = copilot_evaluate(
            {
                "sessionId": "sib",
                "timestamp": 1,
                "cwd": str(proj),
                "toolName": "view",
                "toolArgs": json.dumps({"path": vault_file}),
            }
        )
    elif adapter == "cline":
        result = cline_evaluate(
            {
                "tool_call": {
                    "name": "read_files",
                    "input": {"path": vault_file},
                },
                "workspaceRoots": [str(proj)],
                "cwd": str(proj),
            }
        )
    elif adapter == "kiro":
        result = kiro_evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "read",
                "tool_input": {"path": vault_file},
                "cwd": str(proj),
            }
        )
    elif adapter == "devin":
        result = devin_evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "read",
                "tool_input": {"path": vault_file},
                "cwd": str(proj),
            }
        )
    else:
        result = antigravity_evaluate(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "id": "t",
                    "name": "read_file",
                    "args": {"Path": vault_file},
                },
                "cwd": str(proj),
                "workspacePaths": [str(proj)],
            }
        )
    assert result.get("permission") == "deny", (adapter, result)
    assert result.get("rule_id") in _DENY, (adapter, result)
