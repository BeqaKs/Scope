"""Native tool paths must expand ``$HOME`` / ``~`` like shell argv tokens (D091)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.profiles import get_profile
from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide, expand_agent_path, path_is_secret


def test_expand_agent_path_home_forms(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    target = home / ".ssh" / "id_rsa"
    target.parent.mkdir()
    target.write_text("k\n", encoding="utf-8")
    for raw in (
        str(target),
        "~/.ssh/id_rsa",
        "$HOME/.ssh/id_rsa",
        "${HOME}/.ssh/id_rsa",
    ):
        got = expand_agent_path(raw, home=home)
        assert got == target.resolve(), raw


def test_expand_agent_path_relative_to_base(tmp_path: Path) -> None:
    home = tmp_path / "home"
    base = tmp_path / "vault"
    home.mkdir()
    base.mkdir()
    (base / "secret.txt").write_text("x\n", encoding="utf-8")
    got = expand_agent_path("secret.txt", home=home, base=base)
    assert got == (base / "secret.txt").resolve()


def test_decide_custom_protect_dollar_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    vault = home / "NAMS"
    home.mkdir()
    ws.mkdir()
    vault.mkdir()
    (vault / "secret.txt").write_text("x\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SCOPE_PROBE", "1")
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    assert CliRunner().invoke(app, ["protect", str(vault), "--name", "NAMS"]).exit_code == 0
    for path in (
        "$HOME/NAMS/secret.txt",
        "${HOME}/NAMS/secret.txt",
        "~/NAMS/secret.txt",
    ):
        d = decide(
            Action(kind=ActionKind.READ_FILE, path=path, workspace=ws, home=home),
            "balanced",
        )
        assert d.effect == Effect.DENY, path
        assert d.rule_id in {"fs.custom_protected", "fs.protected"}, (path, d)


def test_path_is_secret_dollar_home(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    (home / ".ssh").mkdir()
    (home / ".ssh" / "id_rsa").write_text("k\n", encoding="utf-8")
    prof = get_profile("balanced")
    assert path_is_secret("$HOME/.ssh/id_rsa", home, prof, workspace=ws)
    assert path_is_secret("${HOME}/.ssh/id_rsa", home, prof, workspace=ws)
