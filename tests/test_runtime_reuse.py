"""Runtime stamp reuse: second setup is fast; version/hash mismatch rebuilds."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.runtime import (
    ensure_runtime,
    read_runtime_stamp,
    runtime_dir,
    runtime_python,
    runtime_stamp_path,
)
from scope.cli.main import app
from scope.config.paths import scope_paths

runner = CliRunner()


def test_second_setup_reuses_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    os.environ["HOME"] = str(home)

    r1 = runner.invoke(app, ["setup"])
    assert r1.exit_code == 0, r1.stdout + r1.stderr
    paths = scope_paths()
    stamp1 = read_runtime_stamp(paths)
    assert stamp1 is not None
    py1 = runtime_python(paths).resolve()
    mtime1 = runtime_stamp_path(paths).stat().st_mtime_ns

    t0 = time.monotonic()
    r2 = runner.invoke(app, ["setup"])
    elapsed = time.monotonic() - t0
    assert r2.exit_code == 0, r2.stdout + r2.stderr
    stamp2 = read_runtime_stamp(paths)
    assert stamp2 == stamp1
    assert runtime_python(paths).resolve() == py1
    assert runtime_stamp_path(paths).stat().st_mtime_ns == mtime1
    # Repeat setup should be seconds, not minutes (stamp reuse).
    assert elapsed < 30, f"second setup too slow: {elapsed:.1f}s"


def test_stamp_mismatch_rebuilds_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    os.environ["HOME"] = str(home)

    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    stamp_path = runtime_stamp_path(paths)
    stamp = json.loads(stamp_path.read_text(encoding="utf-8"))
    bad = dict(stamp)
    bad["scope_version"] = "0.0.0-mismatch"
    bad["source_hash"] = "0" * 64
    stamp_path.write_text(json.dumps(bad, indent=2) + "\n", encoding="utf-8")
    sentinel = runtime_dir(paths) / "SENTINEL"
    sentinel.write_text("stale", encoding="utf-8")

    ensure_runtime(paths, rebuild=False)
    new_stamp = read_runtime_stamp(paths)
    assert new_stamp is not None
    assert new_stamp.get("source_hash") != "0" * 64
    assert new_stamp.get("scope_version") != "0.0.0-mismatch"
    assert new_stamp.get("source_hash") == stamp.get("source_hash")
    assert not sentinel.exists()
    assert runtime_python(paths).is_file()


def test_rebuild_runtime_flag_forces_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    os.environ["HOME"] = str(home)

    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    before = read_runtime_stamp(paths)
    assert before is not None
    sentinel = runtime_dir(paths) / "SENTINEL"
    sentinel.write_text("x", encoding="utf-8")

    # --rebuild-runtime skips template seed and does a full replace.
    monkeypatch.delenv("SCOPE_TEST_RUNTIME_TEMPLATE", raising=False)
    result = runner.invoke(app, ["setup", "--rebuild-runtime"])
    assert result.exit_code == 0, result.stdout + result.stderr
    assert not sentinel.exists()
    after = read_runtime_stamp(paths)
    assert after is not None
    assert after.get("source_hash") == before.get("source_hash")


def test_compute_source_hash_tracks_package_py(tmp_path: Path) -> None:
    """D032: adding a package .py changes the content hash (isolated tree)."""
    from scope.adapters.cursor.runtime import compute_source_hash

    project = tmp_path / "proj"
    pkg = project / "src" / "scope"
    pkg.mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        '[project]\nname = "t"\nversion = "0"\n',
        encoding="utf-8",
    )
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    before = compute_source_hash(project)
    (pkg / "extra_mod.py").write_text("x = 1\n", encoding="utf-8")
    assert compute_source_hash(project) != before


def test_changing_package_source_triggers_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D032: a changed source hash invalidates the runtime stamp (xdist-safe)."""
    from scope.adapters.cursor.runtime import ensure_runtime
    from scope.core.labels import CoverageLabel
    from scope.verification.doctor import run_doctor

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    os.environ["HOME"] = str(home)

    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    before = read_runtime_stamp(paths)
    assert before is not None

    sentinel = runtime_dir(paths) / "SENTINEL"
    sentinel.write_text("stale-runtime", encoding="utf-8")

    # Do not mutate the live checkout — that races under pytest-xdist.
    fake_hash = "a" * 64
    assert before.get("source_hash") != fake_hash
    monkeypatch.setattr(
        "scope.adapters.cursor.runtime.compute_source_hash",
        lambda _project: fake_hash,
    )

    checks = {c.name: c for c in run_doctor(paths)}
    assert checks["runtime_source"].label == CoverageLabel.FAILED
    assert "stale" in checks["runtime_source"].detail.lower()

    ensure_runtime(paths, rebuild=False)
    after = read_runtime_stamp(paths)
    assert after is not None
    assert after.get("source_hash") == fake_hash
    assert not sentinel.exists()
