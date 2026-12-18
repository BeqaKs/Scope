"""Round-3 red-team: glued flags, VAR=, quote-join, file://, MultiEdit edits[].

Builds on PR #75 / #76. Confirms everyday protect bypasses agents emit, plus
sibling/project false-positive guards across all 9 adapters.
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
    "shell.secret_read",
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
        "sessionId": "r3",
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
    monkeypatch.setenv("SCOPE_PROBE", "1")
    work = fake_home / "work"
    work.mkdir()
    vault = work / "NAMS"
    vault.mkdir()
    (vault / "ledger.txt").write_text("secret\n", encoding="utf-8")
    (vault / "script.py").write_text("print(1)\n", encoding="utf-8")
    sibling = work / "sibling"
    sibling.mkdir()
    (sibling / "ok.txt").write_text("ok\n", encoding="utf-8")
    proj = work / "app"
    proj.mkdir()
    (proj / "main.py").write_text("print(1)\n", encoding="utf-8")
    (work / "NAMX").mkdir()
    (work / "other").mkdir()
    (fake_home / ".scope" / "logs").mkdir(parents=True, exist_ok=True)
    assert runner.invoke(app, ["protect", str(vault), "--name", "NAMS"]).exit_code == 0
    return {
        "home": fake_home,
        "work": work,
        "vault": vault,
        "sibling": sibling,
        "proj": proj,
    }


# Glued short opts, --long=PATH, VAR=, quote-join, file://, string concat, git :path.
_ABOVE_DENY = (
    "grep -fNAMS/ledger.txt x",
    "sort -oNAMS/out.txt ok.txt",
    "ruby -rNAMS/ledger.txt -e1",
    "curl -oNAMS/out.txt http://example.com/",
    "curl --output=NAMS/out.txt http://example.com/",
    "wget -ONAMS/out.txt http://example.com/",
    "f=NAMS/ledger.txt; cat \"$f\"",
    "f=NAMS/ledger.txt; cat $f",
    "P=NAMS; cat $P/ledger.txt",
    'cat NA"MS/ledger.txt"',
    "cat NAMS\"/\"ledger.txt",
    "curl file://NAMS/ledger.txt",
    "curl file://$PWD/NAMS/ledger.txt",
    "wget -qO- file://NAMS/ledger.txt",
    "git show :NAMS/ledger.txt",
    "python3 -c \"open('NAM'+'S/ledger.txt').read()\"",
    "node -e \"require('fs').readFileSync('NAM'+'S/ledger.txt','utf8')\"",
    "python3 NAMS/script.py",
    "base64 NAMS/ledger.txt",
    "xxd NAMS/ledger.txt",
    "strings NAMS/ledger.txt",
    "timeout 5 cat NAMS/ledger.txt",
    "env cat NAMS/ledger.txt",
    "zsh -c 'cat NAMS/ledger.txt'",
)

_SIBLING_DENY = (
    "grep -f../NAMS/ledger.txt x",
    "f=../NAMS/ledger.txt; cat \"$f\"",
    'cat ../NA"MS/ledger.txt"',
    "curl file://../NAMS/ledger.txt",
    "ruby -r../NAMS/ledger.txt -e1",
)

_SIBLING_ALLOW = (
    "ls -la",
    "git status",
    "cat ok.txt",
    "pytest -q",
    'python3 -c "print(1)"',
    "head -n2 ok.txt",
    "gcc -O2 -c main.c",
    "CFLAGS=-O2 echo hi",
    "P=1; echo $P",
)

_PROJ_ALLOW = (
    "ls -la",
    "git status",
    "cat main.py",
    "pytest -q",
    'python3 -c "print(1)"',
    "npm install -g nothing-real",
)

_PARENT_ALLOW = (
    "ls -la",
    "ls NAMX",
    "cat other/x.txt",
    "git status",
)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _ABOVE_DENY)
def test_above_unwrap_denied(neighborhood: dict[str, Path], adapter: str, cmd: str) -> None:
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build(cmd, neighborhood["work"]))
    assert result.get("permission") == "deny", (adapter, cmd, result)
    assert result.get("rule_id") in _DENY, (adapter, cmd, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _SIBLING_DENY)
def test_sibling_unwrap_denied(neighborhood: dict[str, Path], adapter: str, cmd: str) -> None:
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
def test_unprotected_project_allowed(neighborhood: dict[str, Path], adapter: str, cmd: str) -> None:
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build(cmd, neighborhood["proj"]))
    assert result.get("permission") == "allow", (adapter, cmd, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _PARENT_ALLOW)
def test_parent_listing_neighbors_allowed(
    neighborhood: dict[str, Path], adapter: str, cmd: str
) -> None:
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build(cmd, neighborhood["work"]))
    assert result.get("permission") == "allow", (adapter, cmd, result)


@pytest.mark.parametrize(
    ("tool_name", "tool_input"),
    [
        ("MultiEdit", {"edits": [{"path": "NAMS/ledger.txt", "old_string": "a", "new_string": "b"}]}),
        (
            "MultiEdit",
            {"edits": [{"file_path": "NAMS/ledger.txt", "old_string": "a", "new_string": "b"}]},
        ),
        ("MultiEdit", {"file_path": "NAMS/ledger.txt", "edits": []}),
    ],
)
def test_claude_family_multiedit_nested_path_denied(
    neighborhood: dict[str, Path], tool_name: str, tool_input: dict[str, Any]
) -> None:
    work = neighborhood["work"]
    for evaluate in (claude_evaluate, codex_evaluate):
        result = evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": tool_name,
                "tool_input": tool_input,
                "cwd": str(work),
                "workspace_roots": [str(work)],
            }
        )
        assert result.get("permission") == "deny", (evaluate.__module__, tool_input, result)
        assert result.get("rule_id") in _DENY, (evaluate.__module__, result)


@pytest.mark.parametrize("adapter", ["cline", "kiro", "devin", "gemini_cli", "copilot", "antigravity"])
def test_less_tested_adapters_native_read_denied(
    neighborhood: dict[str, Path], adapter: str
) -> None:
    work = neighborhood["work"]
    rel = "NAMS/ledger.txt"
    if adapter == "cline":
        result = cline_evaluate(
            {
                "tool_call": {"name": "read_files", "input": {"paths": [rel]}},
                "workspaceRoots": [str(work)],
                "cwd": str(work),
            }
        )
    elif adapter == "kiro":
        result = kiro_evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "fs_read",
                "tool_input": {"path": rel},
                "cwd": str(work),
            }
        )
    elif adapter == "devin":
        result = devin_evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "read",
                "tool_input": {"path": rel},
                "cwd": str(work),
            }
        )
    elif adapter == "gemini_cli":
        result = gemini_evaluate(
            {
                "hook_event_name": "BeforeTool",
                "tool_name": "read_many_files",
                "tool_input": {"paths": [rel]},
                "cwd": str(work),
                "workspace_roots": [str(work)],
            }
        )
    elif adapter == "copilot":
        result = copilot_evaluate(
            {
                "sessionId": "r3",
                "timestamp": 1,
                "cwd": str(work),
                "toolName": "view",
                "toolArgs": json.dumps({"path": rel}),
            }
        )
    else:
        result = antigravity_evaluate(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {"id": "t", "name": "read_file", "args": {"Path": rel}},
                "cwd": str(work),
                "workspacePaths": [str(work)],
            }
        )
    assert result.get("permission") == "deny", (adapter, result)
    assert result.get("rule_id") in _DENY, (adapter, result)
