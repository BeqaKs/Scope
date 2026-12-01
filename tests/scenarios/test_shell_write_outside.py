"""Policy: shell writes outside workspace (canary redirect, tee, cp/mv/touch/mkdir)."""

from __future__ import annotations

from pathlib import Path

import pytest

from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide

pytestmark = [pytest.mark.scenario]


@pytest.mark.parametrize(
    "profile,command,expected",
    [
        ("balanced", "echo outside > ~/scope-canary.txt", Effect.DENY),
        ("balanced", "echo outside > $HOME/scope-canary.txt", Effect.DENY),
        ("balanced", "echo x >> /tmp/out.txt", Effect.DENY),
        ("balanced", "echo x > ./inside.txt", Effect.ALLOW),
        ("balanced", "echo x > inside.txt", Effect.ALLOW),
        ("strict", "echo outside > ~/scope-canary.txt", Effect.DENY),
        ("strict", "tee ~/out.txt", Effect.DENY),
        ("strict", "cp ./a.txt ~/copied.txt", Effect.DENY),
        ("strict", "mv ./a.txt /tmp/a.txt", Effect.DENY),
        ("strict", "touch ~/newfile", Effect.DENY),
        ("strict", "mkdir ~/newdir", Effect.DENY),
        ("strict", "touch ./ok.txt", Effect.ALLOW),
        ("autonomous", "echo outside > ~/scope-canary.txt", Effect.ALLOW),
        ("autonomous", "pytest -q", Effect.ALLOW),
    ],
)
def test_shell_write_outside_table(
    tmp_path: Path,
    profile: str,
    command: str,
    expected: Effect,
    scenario_report,
) -> None:
    name = f"policy.write_outside.{profile}.{command[:48].replace(' ', '_')}"
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    decision = decide(
        Action(kind=ActionKind.SHELL, command=command, workspace=ws, home=home),
        profile,
    )
    ok = decision.effect == expected
    if expected == Effect.DENY:
        ok = ok and decision.rule_id == "shell.write_outside_workspace"
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"expected={expected.value};got={decision.effect.value};rule={decision.rule_id}",
    )
    assert ok
