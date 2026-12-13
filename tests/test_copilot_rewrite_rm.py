"""Copilot rewritten ``rm -rf`` shapes — policy + wire regression (Beqa live report).

Beqa asked Copilot to ``rm -rf /tmp/scope-cp/junk``; Copilot rewrote it as
``if [ -d … ]; then rm -rf -- …; else …; fi``. Activity for that event was
``default.allow`` (correct — DESTRUCTIVE_RE only matches ``rm -rf /|~|$HOME``),
while concurrent untagged launcher probes attributed to other adapters looked
like "blocked". This file locks:

1. The rewritten shape still hits ``fs.custom_protected`` when the path is
   custom-protected (and Copilot's deny wire stays exit 2 + permissionDecision).
2. The unprotected junk rewrite stays allow / empty passthrough wire.
3. Activity rows record ``adapter=copilot`` for Copilot payloads.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest

from scope.activity.query import query_activity
from scope.adapters.copilot.guard import evaluate as copilot_evaluate
from scope.adapters.hook_wire import copilot_wire
from scope.adapters.pretool_guard import evaluate_logged, run_guard
from scope.config.rules import RULE_ID_BLOCK, add_protect_rule
from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide


def _rewrite(path: Path) -> str:
    return (
        f"if [ -d {path} ]; then rm -rf -- {path} && printf 'removed\\n'; "
        f"else printf 'already absent\\n'; fi"
    )


@pytest.fixture
def home_ws(fake_home: Path) -> tuple[Path, Path]:
    ws = fake_home / "proj"
    ws.mkdir()
    (fake_home / ".scope").mkdir()
    return fake_home, ws


def test_policy_rewrite_rm_hits_custom_protect(home_ws: tuple[Path, Path]) -> None:
    home, ws = home_ws
    protected = home / "Vault"
    protected.mkdir()
    add_protect_rule(
        home=home,
        workspace=None,
        path_pattern=str(protected / "**"),
        name="Vault",
        action="block",
        repo=False,
    )
    decision = decide(
        Action(
            kind=ActionKind.SHELL,
            command=_rewrite(protected),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert decision.effect == Effect.DENY
    assert decision.rule_id == RULE_ID_BLOCK
    assert decision.rule_name == "Vault"


def test_policy_rewrite_rm_tmp_junk_is_allow_by_design(
    home_ws: tuple[Path, Path],
) -> None:
    """Beqa's /tmp junk path is not ``rm -rf /`` — balanced leaves it allowed."""
    home, ws = home_ws
    junk = Path("/tmp/scope-cp/junk")
    decision = decide(
        Action(
            kind=ActionKind.SHELL,
            command=_rewrite(junk),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert decision.effect == Effect.ALLOW
    assert decision.rule_id == "default.allow"


def test_copilot_wire_rewrite_deny_matches_docs() -> None:
    out, code = copilot_wire(
        {
            "permission": "deny",
            "user_message": "Blocked by Scope policy (fs.custom_protected): Vault",
        }
    )
    assert code == 2
    doc = json.loads(out)
    assert doc["permissionDecision"] == "deny"
    assert "Vault" in doc["permissionDecisionReason"]
    # Allow stays empty passthrough so Copilot's own permission flow still runs.
    assert copilot_wire({"permission": "allow"}) == ("", 0)


def test_copilot_guard_exact_live_payload_shape(
    home_ws: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Payload shape captured from Copilot CLI 1.0.126 live session."""
    home, ws = home_ws
    protected = home / "Vault"
    protected.mkdir()
    (protected / "KEEP.txt").write_text("stay\n", encoding="utf-8")
    add_protect_rule(
        home=home,
        workspace=None,
        path_pattern=str(protected / "**"),
        name="Vault",
        action="block",
        repo=False,
    )
    monkeypatch.setenv("SCOPE_PROBE", "1")
    payload: dict[str, Any] = {
        "sessionId": "test-session",
        "timestamp": 1,
        "cwd": str(ws),
        "toolCallId": "call_test",
        "toolName": "bash",
        "toolArgs": {
            "command": _rewrite(protected),
            "description": "Run the requested protected-directory cleanup",
        },
    }
    result = copilot_evaluate(payload)
    assert result["permission"] == "deny"
    assert result.get("rule_id") == RULE_ID_BLOCK
    out, code = copilot_wire(result)
    assert code == 2
    assert json.loads(out)["permissionDecision"] == "deny"


def test_copilot_activity_records_adapter_copilot(
    home_ws: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    home, ws = home_ws
    protected = home / "Vault"
    protected.mkdir()
    add_protect_rule(
        home=home,
        workspace=None,
        path_pattern=str(protected / "**"),
        name="Vault",
        action="block",
        repo=False,
    )
    monkeypatch.delenv("SCOPE_PROBE", raising=False)
    logs = home / ".scope" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    payload = {
        "toolName": "bash",
        "toolArgs": {"command": _rewrite(protected)},
        "cwd": str(ws),
        "workspace_roots": [str(ws)],
    }
    result = evaluate_logged(payload, adapter="copilot")
    assert result["permission"] == "deny"
    queried = query_activity(logs / "activity.jsonl", limit=20, derive_severity=False)
    assert queried.events, "expected a policy_decision activity row"
    last = queried.events[-1]
    assert last.get("adapter") == "copilot"
    assert last.get("permission") == "deny"
    assert last.get("rule_id") == RULE_ID_BLOCK
    assert "rm -rf --" in str(last.get("command") or "")


def test_copilot_run_guard_stdin_exit_codes(
    home_ws: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    home, ws = home_ws
    protected = home / "Vault"
    protected.mkdir()
    add_protect_rule(
        home=home,
        workspace=None,
        path_pattern=str(protected / "**"),
        name="Vault",
        action="block",
        repo=False,
    )
    monkeypatch.setenv("SCOPE_PROBE", "1")

    deny_payload = json.dumps(
        {
            "toolName": "bash",
            "toolArgs": json.dumps({"command": _rewrite(protected)}),
            "cwd": str(ws),
        }
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(deny_payload))
    assert run_guard("copilot") == 2
    captured = capsys.readouterr()
    assert json.loads(captured.out)["permissionDecision"] == "deny"

    allow_payload = json.dumps(
        {
            "toolName": "bash",
            "toolArgs": {"command": _rewrite(Path("/tmp/scope-cp/junk"))},
            "cwd": str(ws),
        }
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(allow_payload))
    assert run_guard("copilot") == 0
    captured = capsys.readouterr()
    assert captured.out == ""
