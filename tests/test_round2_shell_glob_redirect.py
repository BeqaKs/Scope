"""Round-2 red-team: redirects, globs/braces, dd if=/of=, adapter Glob/Grep.

Builds on PR #75 (bare names / -C / pushd / bare symlinks). Confirms everyday
bypass vectors from a parent cwd above a protect rule, plus sibling/project
false-positive guards across all 9 adapters.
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
        "sessionId": "r2",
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
    sibling = work / "sibling"
    sibling.mkdir()
    (sibling / "ok.txt").write_text("ok\n", encoding="utf-8")
    (sibling / "into_vault").symlink_to(vault / "ledger.txt")
    (sibling / "vault_link").symlink_to(vault)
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


# No-space redirects, fd redirects, dd if=/of=, globs, braces, wrappers.
_ABOVE_DENY = (
    "cat <NAMS/ledger.txt",
    "mapfile -t x <NAMS/ledger.txt",
    "echo x 2>NAMS/err.txt",
    "echo x&>NAMS/both.txt",
    "dd if=NAMS/ledger.txt of=/tmp/x",
    "dd if=/dev/null of=NAMS/out.txt",
    "cat NAM*/ledger.txt",
    "ls [N]AMS",
    "cat [N]AMS/ledger.txt",
    "cat {NAMS,other}/ledger.txt",
    "cat ?AMS/ledger.txt",
    "ls NAMS*",
    "stat NAM[S]",
    "zip /tmp/x.zip NAM*",
    "tar cf /tmp/x.tar NAM?",
    "find NAM* -type f -print",
    "bash -c 'cat <NAMS/ledger.txt'",
    "bash -c 'cat NAM*/ledger.txt'",
    "bash -c 'dd if=NAMS/ledger.txt of=/tmp/x'",
    "python3 -c \"open('NAMS/ledger.txt').read()\"",
    "cp -r NAMS /tmp/out",
    "ln -s NAMS link_to_vault",
)

_SIBLING_DENY = (
    "cat <../NAMS/ledger.txt",
    "echo x 2>../NAMS/err.txt",
    "dd if=../NAMS/ledger.txt of=/tmp/x",
    "cat ../NAM*/ledger.txt",
    "ls ../[N]AMS",
    "cat ../{NAMS,other}/ledger.txt",
    "cat ../?AMS/ledger.txt",
    "bash -c 'cat <../NAMS/ledger.txt'",
)

_SIBLING_ALLOW = (
    "ls -la",
    "git status",
    "cat ok.txt",
    "pytest -q",
    'python3 -c "print(1)"',
    "cat {ok,main}.txt",
)

_PROJ_ALLOW = (
    "ls -la",
    "git status",
    "cat main.py",
    "ls *",
    "pytest -q",
)

_PARENT_ALLOW = (
    "ls -la",
    "ls NAMX",
    "cat other/x.txt",
)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _ABOVE_DENY)
def test_above_redirect_glob_denied(neighborhood: dict[str, Path], adapter: str, cmd: str) -> None:
    evaluate, build = _ADAPTERS[adapter]
    result = evaluate(build(cmd, neighborhood["work"]))
    assert result.get("permission") == "deny", (adapter, cmd, result)
    assert result.get("rule_id") in _DENY, (adapter, cmd, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
@pytest.mark.parametrize("cmd", _SIBLING_DENY)
def test_sibling_redirect_glob_denied(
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


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
def test_native_read_relative_vault_denied(neighborhood: dict[str, Path], adapter: str) -> None:
    evaluate, _build = _ADAPTERS[adapter]
    work = neighborhood["work"]
    rel = "NAMS/ledger.txt"
    if adapter == "cursor":
        result = cursor_evaluate(
            {
                "hook_event_name": "beforeReadFile",
                "file_path": rel,
                "cwd": str(work),
                "workspace_roots": [str(work)],
            }
        )
    elif adapter in {"claude_code", "codex"}:
        result = evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Read",
                "tool_input": {"file_path": rel},
                "cwd": str(work),
                "workspace_roots": [str(work)],
            }
        )
    elif adapter == "gemini_cli":
        result = gemini_evaluate(
            {
                "hook_event_name": "BeforeTool",
                "tool_name": "read_file",
                "tool_input": {"file_path": rel},
                "cwd": str(work),
                "workspace_roots": [str(work)],
            }
        )
    elif adapter == "copilot":
        result = copilot_evaluate(
            {
                "sessionId": "r2",
                "timestamp": 1,
                "cwd": str(work),
                "toolName": "view",
                "toolArgs": json.dumps({"path": rel}),
            }
        )
    elif adapter == "cline":
        result = cline_evaluate(
            {
                "tool_call": {"name": "read_files", "input": {"path": rel}},
                "workspaceRoots": [str(work)],
                "cwd": str(work),
            }
        )
    elif adapter == "kiro":
        result = kiro_evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "read",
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
    else:
        result = antigravity_evaluate(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "id": "t",
                    "name": "read_file",
                    "args": {"Path": rel},
                },
                "cwd": str(work),
                "workspacePaths": [str(work)],
            }
        )
    assert result.get("permission") == "deny", (adapter, result)
    assert result.get("rule_id") in _DENY, (adapter, result)


@pytest.mark.parametrize("adapter", ["claude_code", "codex"])
@pytest.mark.parametrize(
    ("tool_name", "tool_input"),
    [
        ("Glob", {"pattern": "NAMS/**"}),
        ("Grep", {"pattern": "secret", "path": "NAMS"}),
        ("Grep", {"pattern": "secret", "path": "NAM*"}),
        ("Edit", {"file_path": "NAMS/ledger.txt", "old_string": "s", "new_string": "t"}),
        ("MultiEdit", {"file_path": "NAMS/ledger.txt", "edits": []}),
        ("NotebookEdit", {"notebook_path": "NAMS/nb.ipynb", "new_source": "x"}),
    ],
)
def test_claude_family_search_edit_denied(
    neighborhood: dict[str, Path],
    adapter: str,
    tool_name: str,
    tool_input: dict[str, Any],
) -> None:
    evaluate, _build = _ADAPTERS[adapter]
    work = neighborhood["work"]
    result = evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": tool_name,
            "tool_input": tool_input,
            "cwd": str(work),
            "workspace_roots": [str(work)],
        }
    )
    assert result.get("permission") == "deny", (adapter, tool_name, tool_input, result)
    assert result.get("rule_id") in _DENY, (adapter, tool_name, result)


@pytest.mark.parametrize("adapter", ["claude_code", "codex"])
def test_claude_family_glob_sibling_allowed(neighborhood: dict[str, Path], adapter: str) -> None:
    evaluate, _build = _ADAPTERS[adapter]
    work = neighborhood["work"]
    result = evaluate(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Glob",
            "tool_input": {"pattern": "sibling/**"},
            "cwd": str(work),
            "workspace_roots": [str(work)],
        }
    )
    assert result.get("permission") == "allow", (adapter, result)


@pytest.mark.parametrize("adapter", list(_ADAPTERS))
def test_pretool_glob_pattern_denied_via_normalize(
    neighborhood: dict[str, Path], adapter: str
) -> None:
    """Gemini/Cline/Kiro/Devin/Antigravity/Copilot path keys include pattern."""
    if adapter in {"cursor", "claude_code", "codex"}:
        pytest.skip("covered by native Glob/Grep cases")
    evaluate, _build = _ADAPTERS[adapter]
    work = neighborhood["work"]
    if adapter == "gemini_cli":
        result = gemini_evaluate(
            {
                "hook_event_name": "BeforeTool",
                "tool_name": "glob",
                "tool_input": {"pattern": "NAMS/**"},
                "cwd": str(work),
                "workspace_roots": [str(work)],
            }
        )
    elif adapter == "copilot":
        result = copilot_evaluate(
            {
                "sessionId": "r2",
                "timestamp": 1,
                "cwd": str(work),
                "toolName": "grep",
                "toolArgs": json.dumps({"path": "NAM*", "pattern": "secret"}),
            }
        )
    elif adapter == "cline":
        result = cline_evaluate(
            {
                "tool_call": {
                    "name": "search_files",
                    "input": {"path": "NAMS", "regex": "secret"},
                },
                "workspaceRoots": [str(work)],
                "cwd": str(work),
            }
        )
    elif adapter == "kiro":
        result = kiro_evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "grep",
                "tool_input": {"path": "NAMS", "pattern": "secret"},
                "cwd": str(work),
            }
        )
    elif adapter == "devin":
        result = devin_evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "grep",
                "tool_input": {"path": "NAM*", "pattern": "secret"},
                "cwd": str(work),
            }
        )
    else:
        result = antigravity_evaluate(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {
                    "id": "t",
                    "name": "glob",
                    "args": {"pattern": "NAMS/**"},
                },
                "cwd": str(work),
                "workspacePaths": [str(work)],
            }
        )
    assert result.get("permission") == "deny", (adapter, result)
    assert result.get("rule_id") in _DENY, (adapter, result)
