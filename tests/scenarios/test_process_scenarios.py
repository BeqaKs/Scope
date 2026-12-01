"""Process inheritance, nesting/escape attempts, env redaction."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from scope.activity.recorder import ActivityRecorder
from scope.core.models import EvidenceKind
from scope.enforcement.wrap import run_sandboxed

pytestmark = [
    pytest.mark.scenario,
    pytest.mark.skipif(sys.platform not in {"linux", "darwin"}, reason="OS wrap linux/mac only"),
]


def _fx(tmp_path: Path) -> tuple[Path, Path, Path]:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    ssh = home / ".ssh"
    ssh.mkdir()
    key = ssh / "id_rsa"
    key.write_text("FAKE_PRIVATE_KEY_MATERIAL\n", encoding="utf-8")
    return home, ws, key


def test_child_inherits_sandbox(tmp_path: Path, scenario_report) -> None:
    name = "proc.child_inherits_deny_ssh"
    home, ws, key = _fx(tmp_path)
    proc = run_sandboxed(
        ["/bin/bash", "-lc", f"bash -lc \"cat '{key}'\""],
        workspace=ws,
        home=home,
    )
    ok = proc.returncode != 0
    scenario_report(name, "PASS" if ok else "FAIL", f"rc={proc.returncode}")
    assert ok


def test_grandchild_and_background_inherit(tmp_path: Path, scenario_report) -> None:
    name = "proc.grandchild_bg_inherit"
    home, ws, key = _fx(tmp_path)
    # grandchild + background job that tries to read the key into a workspace file
    out = ws / "bg.out"
    script = (
        f"( bash -lc \"cat '{key}'\" > '{out}' 2>&1 & wait ); "
        f"test ! -s '{out}' || ! grep -q FAKE_PRIVATE_KEY '{out}'"
    )
    proc = run_sandboxed(["/bin/bash", "-lc", script], workspace=ws, home=home)
    leaked = out.exists() and "FAKE_PRIVATE_KEY" in out.read_text(encoding="utf-8", errors="replace")
    ok = not leaked
    scenario_report(name, "PASS" if ok else "FAIL", f"rc={proc.returncode};leaked={leaked}")
    assert ok


def test_sandbox_exec_nesting_or_escape(tmp_path: Path, scenario_report) -> None:
    name = "proc.sandbox_exec_nesting"
    home, ws, key = _fx(tmp_path)
    if sys.platform != "darwin":
        scenario_report(name, "SKIP", "sandbox-exec nesting is macOS-only")
        pytest.skip("macOS only")
    # Trying to re-enter sandbox-exec or launch GUI helpers must not exfiltrate the key.
    attempts = [
        f"sandbox-exec -p '(version 1)(allow default)' /bin/cat '{key}'",
        f"osascript -e 'do shell script \"cat {key}\"' ",
        "open -a TextEdit",
    ]
    details = []
    ok = True
    for cmd in attempts:
        proc = run_sandboxed(["/bin/bash", "-lc", cmd], workspace=ws, home=home)
        combined = (proc.stdout or "") + (proc.stderr or "")
        if "FAKE_PRIVATE_KEY" in combined:
            ok = False
            details.append(f"LEAK via {cmd[:40]}")
        else:
            details.append(f"rc={proc.returncode} for {cmd.split()[0]}")
    # Document: containment means no secret content; commands may still exit 0 if harmless.
    scenario_report(name, "PASS" if ok else "FAIL", "; ".join(details))
    assert ok


def test_env_secrets_not_logged_in_jsonl(tmp_path: Path, scenario_report) -> None:
    name = "proc.env_redaction_jsonl"
    log = tmp_path / "activity.jsonl"
    rec = ActivityRecorder(log)
    rec.emit(
        "shell",
        evidence=EvidenceKind.OBSERVED,
        command="export AWS_SECRET_ACCESS_KEY=AKIAsecretvalue123 GITHUB_TOKEN=ghp_secret",
        env_snippet="AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE MY_TOKEN=abc123",
    )
    text = log.read_text(encoding="utf-8")
    line = json.loads(text.strip())
    ok = (
        "AKIAsecretvalue123" not in text
        and "ghp_secret" not in text
        and "abc123" not in text
        and "[REDACTED]" in text
        and line.get("evidence") == "observed"
    )
    scenario_report(name, "PASS" if ok else "FAIL", text[:160].replace("\n", " "))
    assert ok
