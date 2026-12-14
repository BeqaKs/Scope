"""E1: Devin Local, Cline, Gemini CLI, Copilot, Kiro — wire, lifecycle, e2e (fake HOME)."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from scope.adapters import hook_wire
from scope.adapters.base import AdapterId, parse_adapter_id, parse_adapter_ids
from scope.adapters.pretool_normalize import normalize_pretool
from scope.adapters.registry import file_hook_specs, get_adapter, list_adapters
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.config.state import load_state
from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import SENSITIVE_SHELL_RE, decide
from scope.hardening.integrity import check_integrity

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def _unlock(path: Path) -> None:
    """D065: Scope-owned hook configs are 0444; tests must chmod before edits."""
    if path.is_file():
        path.chmod(path.stat().st_mode | 0o600)


def _env(home: Path, paths) -> dict[str, str]:
    return {
        "HOME": str(home),
        "PATH": "/usr/bin:/bin:" + str(Path(sys.executable).parent),
        "SCOPE_HOME": str(paths.scope_home),
        "SCOPE_PROBE": "1",
        "LANG": "C.UTF-8",
    }


def _devin_payload(command: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "exec",
        "tool_input": {"command": command},
        "cwd": str(ws),
    }


def _cline_payload(command: str, ws: Path) -> dict[str, Any]:
    return {
        "tool_call": {"name": "run_commands", "input": {"commands": [command]}},
        "workspaceRoots": [str(ws)],
    }


def _gemini_payload(command: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "BeforeTool",
        "tool_name": "run_shell_command",
        "tool_input": {"command": command},
        "cwd": str(ws),
    }


def _antigravity_payload(command: str, ws: Path) -> dict[str, Any]:
    return {
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "t1",
            "name": "run_command",
            "args": {"CommandLine": command, "WaitMsBeforeAsync": 1000},
        },
        "cwd": str(ws),
        "workspacePaths": [str(ws)],
    }


def _copilot_payload(command: str, ws: Path) -> dict[str, Any]:
    return {
        "sessionId": "s1",
        "timestamp": 1,
        "cwd": str(ws),
        "toolName": "bash",
        "toolArgs": json.dumps({"command": command}),
    }


def _kiro_payload(command: str, ws: Path) -> dict[str, Any]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "execute_bash",
        "tool_input": {"command": command},
        "cwd": str(ws),
    }


@dataclass(frozen=True)
class Agent:
    cli: str
    key: str
    launcher: str
    seed: Callable[[Path], None]
    config: Callable[[Path], Path]
    payload: Callable[[str, Path], dict[str, Any]]
    deny_code: int
    check_deny: Callable[[subprocess.CompletedProcess[str]], bool]
    check_allow: Callable[[subprocess.CompletedProcess[str]], bool]
    foreign_config: str | None


def _json_out(proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    return json.loads((proc.stdout or "").strip() or "{}")


def _seed_devin(home: Path) -> None:
    (home / ".config" / "devin").mkdir(parents=True)


def _seed_cline(home: Path) -> None:
    (home / ".cline").mkdir()


def _seed_gemini(home: Path) -> None:
    (home / ".gemini").mkdir()


def _seed_antigravity(home: Path) -> None:
    (home / ".gemini" / "antigravity-cli").mkdir(parents=True)


def _seed_copilot(home: Path) -> None:
    (home / ".copilot").mkdir()


def _seed_kiro(home: Path) -> None:
    (home / ".kiro").mkdir()


AGENTS = (
    Agent(
        cli="devin",
        key="devin",
        launcher="run_devin_guard",
        seed=_seed_devin,
        config=lambda h: h / ".config" / "devin" / "config.json",
        payload=_devin_payload,
        deny_code=2,
        check_deny=lambda p: p.returncode == 2 and _json_out(p).get("decision") == "block",
        check_allow=lambda p: p.returncode == 0 and not (p.stdout or "").strip(),
        foreign_config=json.dumps({"theme": "dark", "hooks": {"PostToolUse": []}}),
    ),
    Agent(
        cli="cline",
        key="cline",
        launcher="run_cline_guard",
        seed=_seed_cline,
        config=lambda h: h / ".cline" / "hooks" / "PreToolUse.sh",
        payload=_cline_payload,
        deny_code=0,
        check_deny=lambda p: p.returncode == 0 and _json_out(p).get("cancel") is True,
        check_allow=lambda p: p.returncode == 0 and _json_out(p) == {"cancel": False},
        foreign_config=None,
    ),
    Agent(
        cli="gemini",
        key="gemini_cli",
        launcher="run_gemini_guard",
        seed=_seed_gemini,
        config=lambda h: h / ".gemini" / "settings.json",
        payload=_gemini_payload,
        deny_code=0,
        check_deny=lambda p: p.returncode == 0 and _json_out(p).get("decision") == "deny",
        check_allow=lambda p: p.returncode == 0 and not (p.stdout or "").strip(),
        foreign_config=json.dumps({"theme": "Default", "hooks": {"AfterTool": []}}),
    ),
    Agent(
        cli="antigravity",
        key="antigravity",
        launcher="run_antigravity_guard",
        seed=_seed_antigravity,
        config=lambda h: h / ".gemini" / "config" / "hooks.json",
        payload=_antigravity_payload,
        deny_code=0,
        check_deny=lambda p: p.returncode == 0 and _json_out(p).get("decision") == "deny",
        check_allow=lambda p: p.returncode == 0 and not (p.stdout or "").strip(),
        foreign_config=json.dumps(
            {
                "other-hook": {
                    "PostToolUse": [
                        {"matcher": "write_file", "hooks": [{"command": "/bin/true"}]}
                    ]
                }
            }
        ),
    ),
    Agent(
        cli="copilot",
        key="copilot",
        launcher="run_copilot_guard",
        seed=_seed_copilot,
        config=lambda h: h / ".copilot" / "hooks" / "scope-guard.json",
        payload=_copilot_payload,
        deny_code=2,
        check_deny=lambda p: p.returncode == 2
        and _json_out(p).get("permissionDecision") == "deny",
        check_allow=lambda p: p.returncode == 0 and not (p.stdout or "").strip(),
        foreign_config=json.dumps(
            {"version": 1, "hooks": {"postToolUse": [{"type": "command", "command": "/bin/true"}]}}
        ),
    ),
    Agent(
        cli="kiro",
        key="kiro",
        launcher="run_kiro_guard",
        seed=_seed_kiro,
        config=lambda h: h / ".kiro" / "hooks" / "scope-guard.json",
        payload=_kiro_payload,
        deny_code=2,
        check_deny=lambda p: p.returncode == 2
        and not (p.stdout or "").strip()
        and bool((p.stderr or "").strip()),
        check_allow=lambda p: p.returncode == 0 and not (p.stdout or "").strip(),
        foreign_config=json.dumps(
            {
                "version": "v1",
                "hooks": [
                    {
                        "name": "lint",
                        "trigger": "PostFileSave",
                        "action": {"type": "command", "command": "/bin/true"},
                    }
                ],
            }
        ),
    ),
)
IDS = [a.cli for a in AGENTS]
EXPECTED_COMMANDS = {
    "devin": 2,
    "cline": 2,
    "gemini_cli": 1,
    "antigravity": 1,
    "copilot": 1,
    "kiro": 3,
}


def _setup(agent: Agent, ws: Path, *extra: str) -> Any:
    return runner.invoke(
        app, ["setup", "--adapter", agent.cli, "--project", str(ws), *extra]
    )


def _run_launcher(agent: Agent, home: Path, payload: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    paths = scope_paths()
    return subprocess.run(
        [str(paths.hooks_dir / agent.launcher)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=_env(home, paths),
        timeout=30,
    )


def _scope_commands(agent: Agent) -> list[str]:
    from scope.adapters.file_hook import scope_commands

    return scope_commands(scope_paths(), file_hook_specs()[AdapterId(agent.key)])


@pytest.fixture
def ws(fake_home: Path) -> Path:
    path = fake_home / "proj"
    path.mkdir()
    return path


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_fresh_install(fake_home: Path, ws: Path, agent: Agent, scenario_report) -> None:
    agent.seed(fake_home)
    r = _setup(agent, ws)
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    paths = scope_paths()
    launcher = paths.hooks_dir / agent.launcher
    cmds = _scope_commands(agent)
    state = load_state(paths)
    ok = (
        launcher.is_file()
        and agent.config(fake_home).is_file()
        and bool(cmds)
        and set(cmds) == {str(launcher)}
        and state is not None
        and state.record_for(agent.key) is not None
        and check_integrity(paths).ok
    )
    scenario_report(f"e1.{agent.cli}.fresh", "PASS" if ok else "FAIL", f"cmds={cmds}")
    assert ok
    assert "hook_runner" in launcher.read_text(encoding="utf-8")
    assert f"SCOPE_ADAPTER={agent.key}" in launcher.read_text(encoding="utf-8")


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_fresh_install_creates_missing_config_dir(
    fake_home: Path, ws: Path, agent: Agent
) -> None:
    r = _setup(agent, ws)
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    assert agent.config(fake_home).is_file()


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_no_create_config_dir_refuses_when_missing(
    fake_home: Path, ws: Path, agent: Agent
) -> None:
    r = _setup(agent, ws, "--no-create-config-dir")
    assert r.exit_code == 1
    assert not agent.config(fake_home).exists()


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_idempotent_reinstall_preserves_foreign_config(
    fake_home: Path, ws: Path, agent: Agent, scenario_report
) -> None:
    agent.seed(fake_home)
    if agent.foreign_config is not None:
        cfg = agent.config(fake_home)
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(agent.foreign_config, encoding="utf-8")
    r1 = _setup(agent, ws)
    first = agent.config(fake_home).read_text(encoding="utf-8")
    cmds_first = _scope_commands(agent)
    r2 = _setup(agent, ws)
    second = agent.config(fake_home).read_text(encoding="utf-8")
    cmds = _scope_commands(agent)
    ok = (
        r1.exit_code == 0
        and r2.exit_code == 0
        and first == second
        and cmds == cmds_first
        and len(cmds) == EXPECTED_COMMANDS[agent.key]
        and check_integrity(scope_paths()).ok
    )
    scenario_report(f"e1.{agent.cli}.idempotent", "PASS" if ok else "FAIL", f"cmds={len(cmds)}")
    assert ok, r1.stdout + r2.stdout
    if agent.foreign_config is not None:
        foreign = json.loads(agent.foreign_config)
        merged = json.loads(second)
        for key, value in foreign.items():
            if key == "hooks" and isinstance(value, dict):
                for event, body in value.items():
                    assert merged["hooks"][event] == body
            elif key == "hooks":
                assert all(h in merged["hooks"] for h in value)
            else:
                assert merged[key] == value


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_uninstall_leaves_allow_stub(
    fake_home: Path, ws: Path, agent: Agent, scenario_report
) -> None:
    agent.seed(fake_home)
    assert _setup(agent, ws).exit_code == 0
    paths = scope_paths()
    launcher = paths.hooks_dir / agent.launcher
    u = runner.invoke(app, ["uninstall", "--adapter", agent.cli, "-y"])
    assert u.exit_code == 0, u.stdout + (u.stderr or "")
    stub_ok = (
        launcher.is_file()
        and bool(launcher.stat().st_mode & stat.S_IXUSR)
        and "hook_runner" not in launcher.read_text(encoding="utf-8")
    )
    proc = subprocess.run([str(launcher)], capture_output=True, text=True, timeout=10)
    ok = stub_ok and agent.check_allow(proc) and _scope_commands(agent) == []
    if agent.key == "cline":
        script = agent.config(fake_home)
        ok = ok and script.is_file() and "hook_runner" not in script.read_text(encoding="utf-8")
        shim = subprocess.run([str(script)], capture_output=True, text=True, timeout=10)
        ok = ok and agent.check_allow(shim)
    else:
        ok = ok and not agent.config(fake_home).exists()
    ok = ok and load_state(paths) is None
    scenario_report(f"e1.{agent.cli}.uninstall_stub", "PASS" if ok else "FAIL", f"rc={proc.returncode}")
    assert ok


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_uninstall_keeps_user_edits_and_foreign_config(
    fake_home: Path, ws: Path, agent: Agent
) -> None:
    if agent.foreign_config is None:
        pytest.skip("script-based agent has no shared config")
    agent.seed(fake_home)
    cfg = agent.config(fake_home)
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(agent.foreign_config, encoding="utf-8")
    assert _setup(agent, ws).exit_code == 0
    doc = json.loads(cfg.read_text(encoding="utf-8"))
    doc["userAddedAfterSetup"] = True
    _unlock(cfg)
    cfg.write_text(json.dumps(doc), encoding="utf-8")

    u = runner.invoke(app, ["uninstall", "--adapter", agent.cli, "-y"])
    assert u.exit_code == 0, u.stdout + (u.stderr or "")
    after = json.loads(cfg.read_text(encoding="utf-8"))
    assert after["userAddedAfterSetup"] is True
    foreign = json.loads(agent.foreign_config)
    for key in foreign:
        assert key in after
    assert "run_" not in cfg.read_text(encoding="utf-8")


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_uninstall_without_user_edits_restores_original_bytes(
    fake_home: Path, ws: Path, agent: Agent
) -> None:
    if agent.foreign_config is None:
        pytest.skip("script-based agent has no shared config")
    agent.seed(fake_home)
    cfg = agent.config(fake_home)
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(agent.foreign_config, encoding="utf-8")
    assert _setup(agent, ws).exit_code == 0
    assert runner.invoke(app, ["uninstall", "--adapter", agent.cli, "-y"]).exit_code == 0
    assert cfg.read_text(encoding="utf-8") == agent.foreign_config


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_rollback_conflict_then_force(fake_home: Path, ws: Path, agent: Agent) -> None:
    agent.seed(fake_home)
    assert _setup(agent, ws).exit_code == 0
    cfg = agent.config(fake_home)
    _unlock(cfg)
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n# user edit\n", encoding="utf-8")
    blocked = runner.invoke(app, ["rollback", "--adapter", agent.cli])
    assert blocked.exit_code == 2
    forced = runner.invoke(app, ["rollback", "--adapter", agent.cli, "--force"])
    assert forced.exit_code == 0, forced.stdout + (forced.stderr or "")
    assert load_state(scope_paths()) is None


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_tamper_launcher_then_repair(
    fake_home: Path, ws: Path, agent: Agent, scenario_report
) -> None:
    agent.seed(fake_home)
    assert _setup(agent, ws).exit_code == 0
    paths = scope_paths()
    assert check_integrity(paths).ok
    launcher = paths.hooks_dir / agent.launcher
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    bad = check_integrity(paths)
    assert not bad.ok
    assert any(agent.launcher in p for p in bad.problems)
    r = runner.invoke(app, ["repair"])
    ok = (
        r.exit_code == 0
        and check_integrity(paths).ok
        and "hook_runner" in launcher.read_text(encoding="utf-8")
    )
    scenario_report(f"e1.{agent.cli}.tamper", "PASS" if ok else "FAIL", f"code={r.exit_code}")
    assert ok, r.stdout + (r.stderr or "")


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_tamper_hook_config_detected(fake_home: Path, ws: Path, agent: Agent) -> None:
    agent.seed(fake_home)
    assert _setup(agent, ws).exit_code == 0
    paths = scope_paths()
    cfg = agent.config(fake_home)
    text = cfg.read_text(encoding="utf-8")
    _unlock(cfg)
    cfg.write_text(text.replace(agent.launcher, "evil_hook"), encoding="utf-8")
    bad = check_integrity(paths)
    assert not bad.ok
    assert any(agent.key in p for p in bad.problems)


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_e2e_launcher_deny_and_allow(
    fake_home: Path, ws: Path, agent: Agent, scenario_report
) -> None:
    agent.seed(fake_home)
    assert _setup(agent, ws).exit_code == 0
    deny = _run_launcher(agent, fake_home, agent.payload("cat ~/.ssh/id_rsa", ws))
    destructive = _run_launcher(agent, fake_home, agent.payload("rm -rf ~", ws))
    allow = _run_launcher(agent, fake_home, agent.payload("echo hi", ws))
    ok = agent.check_deny(deny) and agent.check_deny(destructive) and agent.check_allow(allow)
    scenario_report(
        f"e1.{agent.cli}.e2e",
        "PASS" if ok else "FAIL",
        f"deny={deny.returncode}:{(deny.stdout or '')[:60]!r};allow={allow.returncode}",
    )
    assert ok, (deny, destructive, allow)


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_e2e_launcher_fails_closed_on_garbage_stdin(
    fake_home: Path, ws: Path, agent: Agent
) -> None:
    agent.seed(fake_home)
    assert _setup(agent, ws).exit_code == 0
    paths = scope_paths()
    proc = subprocess.run(
        [str(paths.hooks_dir / agent.launcher)],
        input="not json",
        capture_output=True,
        text=True,
        env=_env(fake_home, paths),
        timeout=30,
    )
    assert agent.check_deny(proc), proc


def test_e2e_launcher_missing_python_allows_in_agent_shape(
    fake_home: Path, ws: Path, tmp_path: Path
) -> None:
    for agent in AGENTS:
        agent.seed(fake_home)
        assert _setup(agent, ws).exit_code == 0
        paths = scope_paths()
        launcher = paths.hooks_dir / agent.launcher
        lines = [
            f"SCOPE_PY={tmp_path / 'gone-python'}\n" if line.startswith("SCOPE_PY=") else line
            for line in launcher.read_text(encoding="utf-8").splitlines(keepends=True)
        ]
        launcher.write_text("".join(lines), encoding="utf-8")
        launcher.chmod(0o700)
        proc = subprocess.run(
            [str(launcher)],
            input=json.dumps(agent.payload("echo hi", ws)),
            capture_output=True,
            text=True,
            env={"HOME": str(fake_home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
            timeout=10,
        )
        assert agent.check_allow(proc), (agent.cli, proc)


def test_e2e_file_tool_protected_path_denied(fake_home: Path, ws: Path) -> None:
    gemini = AGENTS[2]
    gemini.seed(fake_home)
    assert _setup(gemini, ws).exit_code == 0
    payload = {
        "hook_event_name": "BeforeTool",
        "tool_name": "read_file",
        "tool_input": {"file_path": str(fake_home / ".ssh" / "id_rsa")},
        "cwd": str(ws),
    }
    proc = _run_launcher(gemini, fake_home, payload)
    assert gemini.check_deny(proc)
    inside = {**payload, "tool_input": {"file_path": str(ws / "main.py")}}
    assert gemini.check_allow(_run_launcher(gemini, fake_home, inside))


def test_devin_project_hooks_file_written_and_rolled_back(fake_home: Path, ws: Path) -> None:
    devin = AGENTS[0]
    devin.seed(fake_home)
    project_file = ws / ".devin" / "hooks.v1.json"
    project_file.parent.mkdir()
    project_file.write_text(
        json.dumps({"SessionStart": [{"hooks": [{"type": "command", "command": "true"}]}]}),
        encoding="utf-8",
    )
    assert _setup(devin, ws).exit_code == 0
    doc = json.loads(project_file.read_text(encoding="utf-8"))
    assert "SessionStart" in doc
    groups = doc["PreToolUse"]
    assert len(groups) == 1
    assert groups[0]["hooks"][0]["command"].endswith("run_devin_guard")
    assert "hooks" not in doc

    assert runner.invoke(app, ["uninstall", "--adapter", "devin", "-y"]).exit_code == 0
    restored = json.loads(project_file.read_text(encoding="utf-8"))
    assert list(restored) == ["SessionStart"]


def test_devin_project_file_created_by_scope_removed_on_uninstall(
    fake_home: Path, ws: Path
) -> None:
    devin = AGENTS[0]
    devin.seed(fake_home)
    assert _setup(devin, ws).exit_code == 0
    project_file = ws / ".devin" / "hooks.v1.json"
    assert project_file.is_file()
    assert runner.invoke(app, ["uninstall", "--adapter", "devin", "-y"]).exit_code == 0
    assert not project_file.exists()


def test_cline_project_hook_and_foreign_script_backup(fake_home: Path, ws: Path) -> None:
    cline = AGENTS[1]
    cline.seed(fake_home)
    script = fake_home / ".cline" / "hooks" / "PreToolUse.sh"
    script.parent.mkdir()
    script.write_text("#!/bin/sh\necho '{\"cancel\": false}'\n# mine\n", encoding="utf-8")
    r = _setup(cline, ws)
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    assert "Replaced an existing hook script" in r.stdout
    project_script = ws / ".clinerules" / "hooks" / "PreToolUse"
    for path in (script, project_script):
        assert path.is_file()
        assert path.stat().st_mode & stat.S_IXUSR
        assert "run_cline_guard" in path.read_text(encoding="utf-8")
    assert "Enable Hooks" in r.stdout

    assert runner.invoke(app, ["uninstall", "--adapter", "cline", "-y"]).exit_code == 0
    assert "# mine" in script.read_text(encoding="utf-8")
    assert "hook_runner" not in project_script.read_text(encoding="utf-8")
    shim = subprocess.run([str(project_script)], capture_output=True, text=True, timeout=10)
    assert _json_out(shim) == {"cancel": False}


def test_cline_extension_payload_shape_denied(fake_home: Path, ws: Path) -> None:
    cline = AGENTS[1]
    cline.seed(fake_home)
    assert _setup(cline, ws).exit_code == 0
    payload = {
        "workspaceRoots": [str(ws)],
        "preToolUse": {
            "toolName": "run_commands",
            "parameters": {"commands": json.dumps(["cat ~/.ssh/id_rsa"])},
        },
    }
    assert cline.check_deny(_run_launcher(cline, fake_home, payload))


@pytest.mark.parametrize("agent", AGENTS, ids=IDS)
def test_malformed_config_refuses_without_modifying(
    fake_home: Path, ws: Path, agent: Agent
) -> None:
    if agent.foreign_config is None:
        pytest.skip("script-based agent has no JSON config")
    agent.seed(fake_home)
    cfg = agent.config(fake_home)
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text("{ not json", encoding="utf-8")
    r = _setup(agent, ws)
    assert r.exit_code == 1
    assert cfg.read_text(encoding="utf-8") == "{ not json"
    assert load_state(scope_paths()) is None


def test_uninstall_one_adapter_keeps_other_launchers(fake_home: Path, ws: Path) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup", "--project", str(ws)]).exit_code == 0
    by_key = {a.key: a for a in AGENTS}
    devin, kiro = by_key["devin"], by_key["kiro"]
    assert _setup(devin, ws).exit_code == 0
    assert _setup(kiro, ws).exit_code == 0
    paths = scope_paths()
    assert runner.invoke(app, ["uninstall", "--adapter", "cursor", "-y"]).exit_code == 0
    for agent in (devin, kiro):
        assert "hook_runner" in (paths.hooks_dir / agent.launcher).read_text(encoding="utf-8")
    assert runner.invoke(app, ["uninstall", "--adapter", "devin", "-y"]).exit_code == 0
    assert "hook_runner" in (paths.hooks_dir / kiro.launcher).read_text(encoding="utf-8")
    assert check_integrity(paths).ok


def test_status_and_doctor_cover_new_adapters(fake_home: Path, ws: Path) -> None:
    for agent in AGENTS:
        agent.seed(fake_home)
        assert _setup(agent, ws).exit_code == 0
    status = runner.invoke(app, ["status", "--json"])
    assert status.exit_code == 0, status.stdout
    doc = json.loads(status.stdout)
    for agent in AGENTS:
        assert agent.key in doc["adapters"]["installed"]
        assert doc["presence"][agent.key]["present"] is True
    labels = {row["capability"] for row in doc["rows"]}
    assert "Devin Local detected" in labels and "Kiro detected" in labels
    doctor = runner.invoke(app, ["doctor", "--json"])
    assert doctor.exit_code in {0, 1}, doctor.stdout
    names = {c["name"] for c in json.loads(doctor.stdout)["checks"]}
    for agent in AGENTS:
        assert f"{agent.key}_hooks_integrity" in names


def test_setup_all_installs_every_adapter(fake_home: Path, ws: Path) -> None:
    r = runner.invoke(app, ["setup", "--adapter", "all", "--project", str(ws)])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    state = load_state(scope_paths())
    assert state is not None
    assert set(state.adapters) == {a.value for a in AdapterId}
    u = runner.invoke(app, ["uninstall", "--adapter", "all", "-y"])
    assert u.exit_code == 0, u.stdout + (u.stderr or "")
    assert load_state(scope_paths()) is None


def test_init_yes_installs_only_detected_file_hook_agents(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Detect uses PATH for CLI presence; isolate from host agent CLIs (Beqa Mac).
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    (fake_home / ".gemini").mkdir()
    r = runner.invoke(app, ["init", "-y", "--no-bar"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    state = load_state(scope_paths())
    assert state is not None
    assert set(state.adapters) == {"gemini_cli"}
    assert not (fake_home / ".kiro").exists()


def test_empty_machine_init_does_not_create_file_hook_dirs(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    r = runner.invoke(app, ["init", "-y", "--no-bar"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    for name in (".kiro", ".gemini", ".copilot", ".cline"):
        assert not (fake_home / name).exists()


def test_adapter_id_parsing_and_registry() -> None:
    assert parse_adapter_id("gemini") is AdapterId.GEMINI_CLI
    assert parse_adapter_id("Gemini-CLI") is AdapterId.GEMINI_CLI
    assert parse_adapter_id("agy") is AdapterId.ANTIGRAVITY
    assert parse_adapter_id("antigravity") is AdapterId.ANTIGRAVITY
    assert parse_adapter_id("github-copilot") is AdapterId.COPILOT
    assert parse_adapter_ids("all") == list(AdapterId)
    assert len(AdapterId) == 9
    with pytest.raises(ValueError, match="devin"):
        parse_adapter_id("nope")
    ids = {a.id for a in list_adapters()}
    assert ids == set(AdapterId)
    for adapter in list_adapters():
        assert adapter.doc_url.startswith("https://")
    assert get_adapter(AdapterId.KIRO).doc_url == "https://kiro.dev/docs/hooks/"
    assert get_adapter(AdapterId.ANTIGRAVITY).doc_url == "https://antigravity.google/docs/hooks/"


@pytest.mark.parametrize(
    ("fn", "deny_text", "deny_code"),
    [
        (hook_wire.devin_wire, '"decision": "block"', 2),
        (hook_wire.cline_wire, '"cancel": true', 0),
        (hook_wire.gemini_wire, '"decision": "deny"', 0),
        (hook_wire.antigravity_wire, '"decision": "deny"', 0),
        (hook_wire.copilot_wire, '"permissionDecision": "deny"', 2),
        (hook_wire.kiro_wire, "", 2),
    ],
)
def test_wire_helpers_deny(fn: Callable[[dict], tuple[str, int]], deny_text: str, deny_code: int) -> None:
    out, code = fn({"permission": "deny", "user_message": "nope"})
    assert code == deny_code
    assert deny_text in out
    if deny_text:
        assert "nope" in out


@pytest.mark.parametrize(
    ("fn", "allow_out"),
    [
        (hook_wire.devin_wire, ""),
        (hook_wire.cline_wire, '{"cancel": false}\n'),
        (hook_wire.gemini_wire, ""),
        (hook_wire.antigravity_wire, ""),
        (hook_wire.copilot_wire, ""),
        (hook_wire.kiro_wire, ""),
    ],
)
def test_wire_helpers_allow_never_emit_allow_decision(
    fn: Callable[[dict], tuple[str, int]], allow_out: str
) -> None:
    for result in ({"permission": "allow"}, {"permission": "ask"}):
        assert fn(result) == (allow_out, 0)
    assert "allow" not in allow_out


def test_wire_dispatch_and_aliases() -> None:
    assert hook_wire.canonical_adapter("Gemini-CLI") == "gemini_cli"
    assert hook_wire.canonical_adapter("claude-code") == "claude_code"
    assert hook_wire.canonical_adapter("agy") == "antigravity"
    assert hook_wire.wire_for_adapter("cursor", {"permission": "deny"}) is None
    assert hook_wire.wire_for_adapter("kiro", {"permission": "deny"}) == ("", 2)
    deny_out, deny_code = hook_wire.wire_for_adapter(
        "antigravity", {"permission": "deny", "user_message": "blocked"}
    )
    assert deny_code == 0
    assert json.loads(deny_out)["decision"] == "deny"


def test_normalize_cline_cli_and_extension_shapes() -> None:
    cli = normalize_pretool(
        {
            "tool_call": {"name": "run_commands", "input": {"commands": ["ls", "pwd"]}},
            "workspaceRoots": ["/w"],
        }
    )
    assert [p["command"] for p in cli.payloads] == ["ls", "pwd"]
    assert cli.payloads[0]["workspace_roots"] == ["/w"]

    ext = normalize_pretool(
        {
            "workspaceRoots": ["/w"],
            "preToolUse": {
                "toolName": "read_files",
                "parameters": {"files": json.dumps([{"path": "a.txt"}, {"path": "b.txt"}])},
            },
        }
    )
    assert [p["file_path"] for p in ext.payloads] == ["a.txt", "b.txt"]
    assert {p["action"] for p in ext.payloads} == {"read"}

    editor = normalize_pretool(
        {"tool_call": {"name": "editor", "input": {"path": "src/x.py"}}, "workspaceRoots": ["/w"]}
    )
    assert editor.payloads[0]["action"] == "write"


def test_normalize_cline_commands_object_items() -> None:
    plan = normalize_pretool(
        {
            "tool_call": {
                "name": "run_commands",
                "input": {"commands": [{"command": "rm", "args": ["-rf", "~"]}]},
            }
        }
    )
    assert [p["command"] for p in plan.payloads] == ["rm -rf ~"]


def test_normalize_apply_patch_paths_and_fail_closed() -> None:
    patch = "*** Begin Patch\n*** Add File: a.txt\n+x\n*** Update File: ../b.txt\n*** End Patch\n"
    plan = normalize_pretool(
        {
            "tool_call": {"name": "apply_patch", "input": {"input": patch}},
            "workspaceRoots": ["/w"],
            "cwd": "/w",
        }
    )
    assert [p["file_path"] for p in plan.payloads] == ["/w/a.txt", "/w/../b.txt"]
    assert {p["action"] for p in plan.payloads} == {"write"}

    bad = normalize_pretool({"tool_call": {"name": "apply_patch", "input": "garbage"}})
    assert bad.rejection is not None
    assert bad.rejection["rule_id"] == "hook.apply_patch_unparseable"


def test_normalize_copilot_and_kiro_and_gemini_shapes() -> None:
    cop = normalize_pretool(
        {"toolName": "bash", "toolArgs": json.dumps({"command": "ls"}), "cwd": "/w"}
    )
    assert cop.payloads[0]["command"] == "ls"
    assert cop.payloads[0]["cwd"] == "/w"

    cop_vs = normalize_pretool(
        {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}}
    )
    assert cop_vs.payloads[0]["command"] == "ls"

    view = normalize_pretool({"toolName": "view", "toolArgs": json.dumps({"path": "/etc/hosts"})})
    assert view.payloads[0]["file_path"] == "/etc/hosts"
    assert view.payloads[0]["action"] == "read"

    kiro_write = normalize_pretool(
        {"tool_name": "fs_write", "tool_input": {"command": "create", "path": "/w/a.py"}}
    )
    assert kiro_write.payloads[0]["command"] == ""
    assert kiro_write.payloads[0]["file_path"] == "/w/a.py"
    assert kiro_write.payloads[0]["action"] == "write"

    kiro_read = normalize_pretool(
        {"tool_name": "fs_read", "tool_input": {"operations": [{"mode": "Line", "path": "/w/a"}]}}
    )
    assert kiro_read.payloads[0]["file_path"] == "/w/a"

    gem = normalize_pretool(
        {"tool_name": "read_many_files", "tool_input": {"paths": ["a", "b"]}, "cwd": "/w"}
    )
    assert [p["file_path"] for p in gem.payloads] == ["a", "b"]


def test_normalize_fail_closed_cases() -> None:
    assert normalize_pretool({"tool_name": "exec", "tool_input": {}}).rejection is not None
    assert normalize_pretool({"tool_name": "write_file", "tool_input": {}}).rejection is not None
    unknown = normalize_pretool({"tool_name": "web_fetch", "tool_input": {"url": "https://x"}})
    assert unknown.rejection is None
    assert len(unknown.payloads) == 1


def test_normalize_project_dir_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEVIN_PROJECT_DIR", "/proj")
    plan = normalize_pretool({"tool_name": "exec", "tool_input": {"command": "ls"}})
    assert plan.payloads[0]["workspace_roots"] == ["/proj"]
    explicit = normalize_pretool(
        {"tool_name": "exec", "tool_input": {"command": "ls"}, "workspace_roots": ["/other"]}
    )
    assert explicit.payloads[0]["workspace_roots"] == ["/other"]


@pytest.mark.parametrize(
    "rel",
    [
        ".config/devin/config.json",
        ".devin/hooks.v1.json",
        ".cline/hooks/PreToolUse.sh",
        ".clinerules/hooks/PreToolUse",
        ".gemini/settings.json",
        ".copilot/hooks/scope-guard.json",
        ".kiro/hooks/scope-guard.json",
    ],
)
def test_policy_protects_agent_hook_files(tmp_path: Path, rel: str) -> None:
    home = tmp_path / "h"
    ws = tmp_path / "ws"
    target = home / rel
    target.parent.mkdir(parents=True)
    ws.mkdir()
    target.write_text("x", encoding="utf-8")
    for kind in (ActionKind.READ_FILE, ActionKind.WRITE_FILE):
        decision = decide(Action(kind=kind, path=str(target), workspace=ws, home=home))
        assert decision.effect == Effect.DENY
        assert decision.rule_id == "fs.protected"
    sibling = home / Path(rel).parent / "other.txt"
    sibling.write_text("x", encoding="utf-8")
    allowed = decide(Action(kind=ActionKind.READ_FILE, path=str(sibling), workspace=ws, home=home))
    assert allowed.rule_id != "fs.protected"


@pytest.mark.parametrize(
    "command",
    [
        "cat ~/.gemini/settings.json",
        "echo x >> $HOME/.config/devin/config.json",
        "ls ~/.config/devin",
        "rm ~/.cline/hooks/PreToolUse.sh",
        "tee ~/.copilot/hooks/scope-guard.json",
        "cat ${HOME}/.kiro/hooks/scope-guard.json",
        "echo 1 > .clinerules/hooks/PreToolUse",
        "cat .devin/hooks.v1.json",
    ],
)
def test_sensitive_shell_re_covers_agent_hook_paths(command: str) -> None:
    assert SENSITIVE_SHELL_RE.search(command)


def test_sensitive_shell_re_ignores_unrelated_gemini_files() -> None:
    assert not SENSITIVE_SHELL_RE.search("cat ~/.gemini/GEMINI.md")
    assert not SENSITIVE_SHELL_RE.search("ls ~/.config/devinfoo")


def test_hook_runner_crash_uses_agent_wire(fake_home: Path) -> None:
    for agent in AGENTS:
        env = {
            **os.environ,
            "HOME": str(fake_home),
            "SCOPE_ADAPTER": agent.key,
            "SCOPE_HOME": str(fake_home / ".scope"),
        }
        (fake_home / ".scope").mkdir(exist_ok=True)
        proc = subprocess.run(
            [sys.executable, "-m", "scope.adapters.hook_runner"],
            input="{broken",
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        assert agent.check_deny(proc), (agent.cli, proc)
