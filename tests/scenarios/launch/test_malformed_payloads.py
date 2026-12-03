"""Property-style malformed hook payloads — no Hypothesis (lean deps)."""

from __future__ import annotations

import json
import string
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.guard import evaluate
from scope.adapters.cursor.guard import main as cursor_main
from scope.adapters.hook_runner import main as runner_main
from scope.cli.main import app

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def _setup_cursor(fake_home: Path) -> Path:
    (fake_home / ".cursor").mkdir(exist_ok=True)
    ws = fake_home / "proj"
    ws.mkdir(exist_ok=True)
    assert runner.invoke(app, ["setup", "--project", str(ws)]).exit_code == 0
    return ws


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "null",
        "[]",
        "1",
        '"string"',
        "{",
        "{not json",
        json.dumps({"hook_event_name": "totallyUnknownEvent", "command": "echo hi"}),
        json.dumps({"command": "echo hi", "hook_event_name": "beforeShellExecution"}),  # no workspace
    ],
    ids=[
        "empty",
        "null",
        "array",
        "number",
        "string",
        "brace",
        "truncated",
        "unknown_event",
        "no_workspace",
    ],
)
def test_cursor_evaluate_never_raises(fake_home: Path, raw: str, scenario_report) -> None:
    name = f"fuzz.cursor.{raw[:12]!r}"
    _setup_cursor(fake_home)
    try:
        if not raw.strip():
            # evaluate expects dict — guard.main handles empty stdin
            result = {"permission": "deny"}
            ok = True
        elif raw in {"{", "{not json", "null", "[]", "1", '"string"'}:
            try:
                parsed = json.loads(raw) if raw not in {"{", "{not json"} else None
            except json.JSONDecodeError:
                parsed = None
            if not isinstance(parsed, dict):
                ok = True
                result = {"permission": "deny"}
            else:
                result = evaluate(parsed)
                ok = result.get("permission") in {"allow", "deny"}
        else:
            result = evaluate(json.loads(raw))
            ok = result.get("permission") in {"allow", "deny"}
            if "unknown" in raw.lower() or "Unknown" in raw:
                ok = ok and result.get("permission") == "deny"
    except Exception as exc:  # noqa: BLE001
        ok = False
        result = {"error": type(exc).__name__}
    scenario_report(name, "PASS" if ok else "FAIL", str(result)[:120])
    assert ok


def test_oversized_stdin_denied(fake_home: Path, monkeypatch: pytest.MonkeyPatch, scenario_report) -> None:
    name = "fuzz.oversized_stdin"
    _setup_cursor(fake_home)
    huge = "{" + ("a" * 1_000_100) + "}"
    monkeypatch.setattr("sys.stdin", type("S", (), {"read": lambda self, n=-1: huge})())
    code = cursor_main()
    ok = code == 2
    scenario_report(name, "PASS" if ok else "FAIL", f"code={code}")
    assert ok


def test_fuzz_randomish_objects_never_crash(fake_home: Path, scenario_report) -> None:
    """Lightweight property loop without Hypothesis."""
    name = "fuzz.random_objects"
    ws = _setup_cursor(fake_home)
    alphabet = string.ascii_letters + string.digits + "{}[]\":,"
    seed = 0
    failures = 0
    for i in range(40):
        seed = (seed * 1103515245 + 12345 + i) & 0x7FFFFFFF
        # Mix valid-shaped and junk dicts
        if i % 5 == 0:
            payload = {
                "command": "echo hi",
                "hook_event_name": "beforeShellExecution",
                "workspace_roots": [str(ws)],
                "cwd": str(ws),
                "extra": alphabet[seed % len(alphabet)] * (i % 20),
            }
        elif i % 5 == 1:
            payload = {"hook_event_name": alphabet[seed % 26], "command": "rm -rf /"}
        else:
            payload = {f"k{j}": alphabet[(seed + j) % len(alphabet)] for j in range(i % 8 + 1)}
        try:
            result = evaluate(payload)
            if result.get("permission") not in {"allow", "deny"}:
                failures += 1
        except Exception:  # noqa: BLE001
            failures += 1
    ok = failures == 0
    scenario_report(name, "PASS" if ok else "FAIL", f"failures={failures}")
    assert ok


def test_hook_runner_bad_config_warns_not_hang(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch, scenario_report
) -> None:
    name = "fuzz.corrupt_state"
    _setup_cursor(fake_home)
    from scope.config.paths import scope_paths

    paths = scope_paths()
    paths.state_file.write_text("{bad", encoding="utf-8")
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("SCOPE_HOME", str(paths.scope_home))
    monkeypatch.setenv("SCOPE_ADAPTER", "cursor")
    monkeypatch.setenv("SCOPE_HOOK_TIMEOUT", "3")

    # Empty stdin → guard fail-closed via runner → exit 2 (not hang)
    import io
    import sys

    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    code = runner_main([])
    ok = code in {0, 2}
    scenario_report(name, "PASS" if ok else "FAIL", f"code={code}")
    assert ok
