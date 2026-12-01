"""Wrap matcher: realpath roots, quoted paths, hint round-trip (no brew -m scope)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.wrap_shell import (
    build_scoped_command,
    is_properly_scoped,
    parse_scope_run,
    require_scope_run_decision,
)
from scope.cli.main import app

runner = CliRunner()


def test_matcher_accepts_bare_and_runtime_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    assert runner.invoke(app, ["setup", "--wrap-shell"]).exit_code == 0

    ws = tmp_path / "ws"
    ws.mkdir()
    rt_scope = home / ".scope" / "runtime" / "bin" / "scope"
    shim = home / ".scope" / "bin" / "scope"
    assert rt_scope.is_file() or shim.is_file()

    for cmd in (
        f"scope run -w {ws.resolve()} -- echo hi",
        f"{rt_scope} run -w {ws.resolve()} -- echo hi",
        f"{shim} run -w {ws.resolve()} -- echo hi",
        f"scope run -w {ws}/ -- echo hi",
    ):
        assert is_properly_scoped(cmd, workspace=ws, home=home), cmd

    assert not is_properly_scoped(f"scope run -w / -- echo hi", workspace=ws, home=home)
    assert not is_properly_scoped("scope run -w ~ -- echo hi", workspace=ws, home=home)
    assert not is_properly_scoped(f"scope run -w {ws} echo hi", workspace=ws, home=home)


def test_matcher_quoted_workspace_with_spaces(tmp_path: Path) -> None:
    ws = tmp_path / "my project"
    ws.mkdir()
    import shlex

    cmd = f"scope run -w {shlex.quote(str(ws))} -- echo hi"
    parsed = parse_scope_run(cmd)
    assert parsed is not None
    assert parsed["has_double_dash"]
    assert parsed["workspace"] == ws.resolve()
    assert is_properly_scoped(cmd, workspace=ws)


def test_hint_uses_runtime_scope_and_round_trips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    assert runner.invoke(app, ["setup", "--wrap-shell"]).exit_code == 0
    ws = tmp_path / "ws"
    ws.mkdir()

    deny = require_scope_run_decision("echo hi", workspace=ws, home=home)
    assert deny is not None
    msg = deny["agent_message"]
    assert " -m scope " not in msg
    assert "/opt/homebrew/bin/python" not in msg
    hint = msg.split("re-issue this exact command:\n", 1)[1].strip()
    assert is_properly_scoped(hint, workspace=ws, home=home)
    assert require_scope_run_decision(hint, workspace=ws, home=home) is None

    built = build_scoped_command("echo hi", workspace=ws, home=home)
    assert built == hint or is_properly_scoped(built, workspace=ws, home=home)
