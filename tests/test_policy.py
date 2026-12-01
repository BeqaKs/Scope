from pathlib import Path

from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide


def test_deny_ssh_read(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    decision = decide(
        Action(
            kind=ActionKind.READ_FILE,
            path=str(home / ".ssh" / "id_rsa"),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert decision.effect == Effect.DENY
    assert decision.rule_id == "fs.protected"


def test_deny_env_outside_workspace(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    decision = decide(
        Action(
            kind=ActionKind.READ_FILE,
            path=str(home / ".env"),
            workspace=ws,
            home=home,
        ),
        "strict",
    )
    assert decision.effect == Effect.DENY


def test_allow_workspace_write(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    decision = decide(
        Action(
            kind=ActionKind.WRITE_FILE,
            path=str(ws / "main.py"),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert decision.effect == Effect.ALLOW


def test_deny_login_rc_write(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    decision = decide(
        Action(
            kind=ActionKind.WRITE_FILE,
            path=str(home / ".zshrc"),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert decision.effect == Effect.DENY
    assert decision.rule_id == "fs.login_rc_readonly"
