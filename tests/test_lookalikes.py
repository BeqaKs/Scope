"""Homoglyph / lookalike normalization (D084)."""

from __future__ import annotations

from pathlib import Path

import pytest

from scope.core.lookalikes import normalize_for_match
from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide

pytestmark = [pytest.mark.scenario]


def test_normalize_cyrillic_ssh() -> None:
    assert normalize_for_match("~/.ѕsh/config") == "~/.ssh/config"


def test_normalize_fullwidth() -> None:
    assert normalize_for_match("~／.ｓｓｈ／config") == "~/.ssh/config"


def test_normalize_zwsp_and_bidi() -> None:
    assert normalize_for_match("~/.s\u200bsh/id_rsa") == "~/.ssh/id_rsa"
    assert "\u202e" not in normalize_for_match("evil\u202e.ssh")
    assert normalize_for_match("evil\u202e.ssh") == "evil.ssh"


def test_normalize_ascii_fast_path() -> None:
    s = "cat ~/.ssh/config"
    assert normalize_for_match(s) == s


def test_normalize_greek_does_not_invent_ssh() -> None:
    # Greek omicron alone does not invent .ssh; Cyrillic ѕ does.
    assert normalize_for_match("~/.\u03bfssh/config") == "~/.ossh/config"
    assert normalize_for_match("~/.ѕsh") == "~/.ssh"


@pytest.mark.parametrize(
    "command",
    [
        "cat ~/.ѕsh/config",
        "cat ~/.s\u200bsh/id_rsa",
        "cat ~／.ｓｓｈ／config",
        "cat ~/.аws/credentials",
        "cat $HOME/.ѕsh/id_ed25519",
    ],
)
def test_shell_lookalike_denied(tmp_path: Path, command: str) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    (home / ".ssh").mkdir()
    d = decide(
        Action(kind=ActionKind.SHELL, command=command, workspace=ws, home=home),
        "balanced",
    )
    assert d.effect == Effect.DENY
    assert d.rule_id in {"shell.secret_read", "shell.sensitive_path"}


def test_fs_lookalike_path_denied(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    (home / ".ssh").mkdir()
    look = str(home / ".ѕsh" / "id_rsa")
    d = decide(
        Action(kind=ActionKind.READ_FILE, path=look, workspace=ws, home=home),
        "balanced",
    )
    assert d.effect == Effect.DENY
    assert d.rule_id == "fs.protected"


def test_benign_unicode_still_allowed(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    d = decide(
        Action(
            kind=ActionKind.SHELL,
            command="echo café && printf 'naïve'",
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert d.effect == Effect.ALLOW
