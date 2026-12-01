"""scope run chdir: relative writes from outside cwd land in the workspace."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.enforcement.wrap import effective_run_cwd

runner = CliRunner()

pytestmark = [
    pytest.mark.skipif(sys.platform not in {"linux", "darwin"}, reason="OS wrap"),
]


def test_effective_run_cwd_keeps_inside_moves_outside(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    inside = ws / "sub"
    outside = tmp_path / "outside"
    for p in (ws, inside, outside):
        p.mkdir(parents=True)
    assert effective_run_cwd(ws, inside) == inside.resolve()
    assert effective_run_cwd(ws, outside) == ws.resolve()
    assert effective_run_cwd(ws, ws) == ws.resolve()


def test_relative_write_from_outside_cwd_lands_in_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    for p in (home, ws, outside):
        p.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    os.environ["HOME"] = str(home)
    monkeypatch.chdir(outside)

    result = runner.invoke(
        app,
        ["run", "-w", str(ws), "--", "/bin/bash", "-c", "printf ok > relative.txt"],
    )
    assert result.exit_code == 0, result.stdout + result.stderr
    assert (ws / "relative.txt").is_file()
    assert (ws / "relative.txt").read_text(encoding="utf-8") == "ok"
    assert not (outside / "relative.txt").exists()

    # os_run activity includes effective cwd
    log = scope_paths().logs_dir / "activity.jsonl"
    assert log.is_file()
    lines = [
        json.loads(line)
        for line in log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    os_runs = [e for e in lines if e.get("type") == "os_run"]
    assert os_runs
    assert Path(os_runs[-1]["cwd"]).resolve() == ws.resolve()
