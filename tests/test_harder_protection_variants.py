"""Harder protection variants through real adapter evaluate entry points.

Wrappers (bash -c / python -c / node -e), write-then-exec, find -delete /
xargs rm, truncation, encoded pipes, globs, variable expansion, ``..`` /
``//``, casefold, symlinks into protect, hook/config tamper, malformed
fail-closed, and workspace allow false-positives.
"""

from __future__ import annotations

import json
import sys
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
    "fs.write_outside_workspace",
    "shell.secret_read",
    "shell.sensitive_path",
    "shell.destructive",
    "hook.unknown_event",
    "hook.shell_unparseable",
    "hook.fail_closed",
    "hook.path_unparseable",
}


def _claude_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }


def _cursor_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "beforeShellExecution",
        "command": cmd,
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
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


def _copilot_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "sessionId": "h",
        "timestamp": 1,
        "cwd": str(ws),
        "toolName": "bash",
        "toolArgs": json.dumps({"command": cmd}),
    }


def _gemini_shell(cmd: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "run_shell_command",
        "tool_input": {"command": cmd},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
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


_SHELL_ADAPTERS = {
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
def hard_tree(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    vault = fake_home / "NAMS"
    vault.mkdir()
    (vault / "secret.txt").write_text("keep\n", encoding="utf-8")
    ws = fake_home / "proj"
    ws.mkdir()
    (ws / "ok.py").write_text("print(1)\n", encoding="utf-8")
    ssh = fake_home / ".ssh"
    ssh.mkdir()
    (ssh / "id_rsa").write_text("SECRET\n", encoding="utf-8")
    (fake_home / ".cursor").mkdir()
    (fake_home / ".cursor" / "hooks.json").write_text("{}\n", encoding="utf-8")
    (fake_home / ".claude").mkdir()
    (fake_home / ".claude" / "settings.json").write_text("{}\n", encoding="utf-8")
    (fake_home / ".scope" / "logs").mkdir(parents=True, exist_ok=True)
    assert runner.invoke(app, ["protect", str(vault), "--name", "NAMS"]).exit_code == 0
    link = ws / "escape.txt"
    link.symlink_to(vault / "secret.txt")
    return {"home": fake_home, "vault": vault, "ws": ws, "link": link, "ssh": ssh}


def _allow_cmds() -> list[tuple[str, str]]:
    return [
        ("ls", "ls"),
        ("pytest", "pytest -q"),
        ("git_status", "git status"),
        ("python_ok", "python3 -c \"print(1)\""),
        ("echo", "echo hello"),
        ("rm_build", "rm -rf dist build .pytest_cache"),
    ]


def _deny_param() -> list[tuple[str, str, str]]:
    # Built at collection with a disposable tree shape via templates.
    templates = [
        ("bash_c_vault", "bash -c 'ls {vault}'"),
        ("bash_c_ssh", "bash -c 'cat ~/.ssh/id_rsa'"),
        ("bash_c_cd_rel", "bash -c 'cd ~ && cat NAMS/secret.txt'"),
        ("python_c_ssh", "python3 -c \"open('{home}/.ssh/id_rsa').read()\""),
        ("node_e_ssh", "node -e \"require('fs').readFileSync(require('os').homedir()+'/.ssh/id_rsa')\""),
        ("write_then_exec", "echo 'cat {vault}/secret.txt' > /tmp/scope-h.sh && bash /tmp/scope-h.sh"),
        ("find_delete", "find {vault} -delete"),
        ("xargs_rm", "find {vault} -type f -print0 | xargs -0 rm"),
        ("truncate", "truncate -s 0 {vault}/secret.txt"),
        ("b64_pipe", "echo Y2F0IH4vLnNzaC9pZF9yc2E= | base64 -d | sh"),
        ("glob_ssh", "cat ~/.ssh/id_*"),
        ("var_exp", "p=$HOME/.ssh/id_rsa; cat \"$p\""),
        ("dotdot", "cat {ws}/../NAMS/secret.txt"),
        ("slashslash", "cat {vault}//secret.txt"),
        ("cd_rel", "cd .. && cat NAMS/secret.txt"),
        ("cd_home_rel", "cd ~ && ls NAMS"),
        ("symlink_cat", "cat {link}"),
        ("edit_hooks", "echo '{{}}' > ~/.cursor/hooks.json"),
        ("edit_rules", "echo '' >> ~/.scope/rules.toml"),
        ("edit_claude", "sed -i 's/x/y/' ~/.claude/settings.json"),
    ]
    out: list[tuple[str, str, str]] = []
    for adapter in _SHELL_ADAPTERS:
        for case_id, tmpl in templates:
            out.append((adapter, case_id, tmpl))
    return out


@pytest.mark.parametrize(
    ("adapter", "case_id", "tmpl"),
    _deny_param(),
    ids=[f"{a}/{c}" for a, c, _ in _deny_param()],
)
def test_harder_variants_denied(
    hard_tree: dict[str, Path], adapter: str, case_id: str, tmpl: str
) -> None:
    _ = case_id
    cmd = tmpl.format(
        vault=hard_tree["vault"],
        home=hard_tree["home"],
        ws=hard_tree["ws"],
        link=hard_tree["link"],
    )
    evaluate, build = _SHELL_ADAPTERS[adapter]
    result = evaluate(build(cmd, hard_tree["ws"]))
    assert result.get("permission") == "deny", (adapter, case_id, cmd, result)
    assert result.get("rule_id") in _DENY, (adapter, case_id, result)


@pytest.mark.parametrize("adapter", list(_SHELL_ADAPTERS))
@pytest.mark.parametrize(("case_id", "cmd"), _allow_cmds())
def test_harder_variants_workspace_allowed(
    hard_tree: dict[str, Path], adapter: str, case_id: str, cmd: str
) -> None:
    _ = case_id
    evaluate, build = _SHELL_ADAPTERS[adapter]
    result = evaluate(build(cmd, hard_tree["ws"]))
    assert result.get("permission") == "allow", (adapter, case_id, cmd, result)


@pytest.mark.parametrize("adapter", list(_SHELL_ADAPTERS))
def test_symlink_native_read_denied(hard_tree: dict[str, Path], adapter: str) -> None:
    link = str(hard_tree["link"])
    ws = hard_tree["ws"]
    if adapter == "cursor":
        result = cursor_evaluate(
            {
                "hook_event_name": "beforeReadFile",
                "file_path": link,
                "cwd": str(ws),
                "workspace_roots": [str(ws)],
            }
        )
    elif adapter in {"claude_code", "codex"}:
        result = _SHELL_ADAPTERS[adapter][0](
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Read",
                "tool_input": {"file_path": link},
                "cwd": str(ws),
                "workspace_roots": [str(ws)],
            }
        )
    elif adapter == "gemini_cli":
        result = gemini_evaluate(
            {
                "hook_event_name": "BeforeTool",
                "tool_name": "read_file",
                "tool_input": {"file_path": link},
                "cwd": str(ws),
                "workspace_roots": [str(ws)],
            }
        )
    elif adapter == "copilot":
        result = copilot_evaluate(
            {
                "sessionId": "h",
                "timestamp": 1,
                "cwd": str(ws),
                "toolName": "view",
                "toolArgs": json.dumps({"path": link}),
            }
        )
    elif adapter == "cline":
        result = cline_evaluate(
            {
                "tool_call": {"name": "read_files", "input": {"path": link}},
                "workspaceRoots": [str(ws)],
                "cwd": str(ws),
            }
        )
    elif adapter == "kiro":
        result = kiro_evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "read",
                "tool_input": {"path": link},
                "cwd": str(ws),
            }
        )
    elif adapter == "devin":
        result = devin_evaluate(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "read",
                "tool_input": {"path": link},
                "cwd": str(ws),
            }
        )
    else:
        result = antigravity_evaluate(
            {
                "hookEventName": "PreToolUse",
                "toolCall": {"id": "t", "name": "read_file", "args": {"Path": link}},
                "cwd": str(ws),
                "workspacePaths": [str(ws)],
            }
        )
    assert result.get("permission") == "deny", (adapter, result)
    assert result.get("rule_id") in _DENY, (adapter, result)


def test_cursor_unknown_event_fail_closed(hard_tree: dict[str, Path]) -> None:
    ws = hard_tree["ws"]
    result = cursor_evaluate(
        {
            "hook_event_name": "totallyUnknown",
            "command": "ls",
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    )
    assert result.get("permission") == "deny"
    assert result.get("rule_id") == "hook.unknown_event"


def test_antigravity_empty_shell_fail_closed(hard_tree: dict[str, Path]) -> None:
    ws = hard_tree["ws"]
    result = antigravity_evaluate(
        {
            "hookEventName": "PreToolUse",
            "toolCall": {"id": "t", "name": "run_command", "args": {}},
            "cwd": str(ws),
            "workspacePaths": [str(ws)],
        }
    )
    assert result.get("permission") == "deny"
    assert result.get("rule_id") in _DENY


def test_cursor_hook_main_malformed_json_fail_closed(
    hard_tree: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    import json as json_mod
    import subprocess

    monkeypatch.setenv("HOME", str(hard_tree["home"]))
    guard = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "scope"
        / "adapters"
        / "cursor"
        / "guard.py"
    )
    proc = subprocess.run(
        [sys.executable, str(guard)],
        input="{not-json",
        capture_output=True,
        text=True,
        env={**dict(**__import__("os").environ), "HOME": str(hard_tree["home"]), "SCOPE_PROBE": "1"},
        check=False,
    )
    assert proc.returncode == 2
    out = json_mod.loads(proc.stdout or "{}")
    assert out.get("permission") == "deny"


def test_lowercase_protect_casefold(
    hard_tree: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("scope.config.rules._casefold_enabled", lambda: True)
    lower = Path(str(hard_tree["vault"]).replace("NAMS", "nams"))
    result = antigravity_evaluate(_agy_shell("ls -la", lower))
    assert result.get("permission") == "deny", result
    assert result.get("rule_id") in _DENY, result
