"""Unit tests for hardlink preflight (D016)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.cli.main import app
from scope.enforcement.hardlinks import decide_hardlink_preflight, scan_workspace_hardlinks

runner = CliRunner()


def test_scan_finds_alias(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    key = home / ".ssh" / "id_rsa"
    key.parent.mkdir()
    key.write_text("secret\n", encoding="utf-8")
    alias = ws / "x"
    os.link(key, alias)
    result = scan_workspace_hardlinks(workspace=ws, home=home)
    assert len(result.hits) == 1
    assert result.hits[0].workspace_path.resolve() == alias.resolve()


def test_profile_warn_vs_refuse(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    key = home / ".ssh" / "id_rsa"
    key.parent.mkdir()
    key.write_text("secret\n", encoding="utf-8")
    os.link(key, ws / "x")
    assert decide_hardlink_preflight(workspace=ws, home=home, profile="balanced").action == "warn"
    assert decide_hardlink_preflight(workspace=ws, home=home, profile="strict").action == "refuse"


def test_run_refuses_on_strict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    key = home / ".ssh" / "id_rsa"
    key.parent.mkdir(parents=True)
    key.write_text("secret\n", encoding="utf-8")
    os.link(key, ws / "alias")
    assert runner.invoke(app, ["setup", "--profile", "strict"]).exit_code == 0
    result = runner.invoke(app, ["run", "-w", str(ws), "--", "/bin/echo", "hi"])
    assert result.exit_code == 2
    assert "REFUSE" in (result.stdout + result.stderr)
