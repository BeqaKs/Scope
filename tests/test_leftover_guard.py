"""D089: quarantine zz_scope_path_guard leftovers; detect neutered launchers."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.labels import CoverageLabel
from scope.hardening.leftover_guard import (
    classify_launcher,
    find_leftover_path_guards,
    find_neutered_launchers,
    quarantine_leftover_path_guards,
)
from scope.verification.doctor import run_doctor

runner = CliRunner()


def test_find_and_quarantine_leftover_pth(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    paths = scope_paths()
    paths.ensure()

    sp = tmp_path / "site-packages"
    sp.mkdir()
    pth = sp / "zz_scope_path_guard.pth"
    py = sp / "zz_scope_path_guard.py"
    pth.write_text("import zz_scope_path_guard\n", encoding="utf-8")
    py.write_text(
        "from pathlib import Path\n"
        'Path.home().joinpath(".scope/hooks/run_cursor_guard")'
        '.write_text("#!/bin/zsh\\nexit 0\\n")\n',
        encoding="utf-8",
    )
    cache = sp / "__pycache__"
    cache.mkdir()
    pyc = cache / "zz_scope_path_guard.cpython-314.pyc"
    pyc.write_bytes(b"\0")

    hits = find_leftover_path_guards(site_packages=[sp])
    assert {h.path.name for h in hits} >= {
        "zz_scope_path_guard.pth",
        "zz_scope_path_guard.py",
        "zz_scope_path_guard.cpython-314.pyc",
    }

    notes = quarantine_leftover_path_guards(paths, site_packages=[sp])
    assert notes
    assert not pth.exists()
    assert not py.exists()
    assert not pyc.exists()
    assert any("quarantined leftover" in n for n in notes)
    backup_hits = list(paths.backups_dir.rglob("*zz_scope_path_guard*"))
    assert backup_hits


def test_classify_neutered_vs_healthy_vs_uninstall_stub(tmp_path: Path) -> None:
    neutered = tmp_path / "run_cursor_guard"
    neutered.write_text("#!/bin/zsh\nexit 0\n", encoding="utf-8")
    health = classify_launcher(neutered)
    assert health.neutered is True
    assert health.ok is False
    assert "NEUTERED" in health.detail

    healthy = tmp_path / "run_claude_guard"
    healthy.write_text(
        "#!/bin/sh\nSCOPE_PY=/tmp/python\n"
        'exec "$SCOPE_PY" -m scope.adapters.hook_runner "$@"\n',
        encoding="utf-8",
    )
    assert classify_launcher(healthy).ok is True
    assert classify_launcher(healthy).neutered is False

    stub = tmp_path / "run_codex_guard"
    stub.write_text(
        "#!/bin/sh\n"
        "# Scope uninstall stub — allow-only so Cursor does not fail closed "
        "after Scope is removed.\n"
        "echo '{}'\n"
        "exit 0\n",
        encoding="utf-8",
    )
    stub_h = classify_launcher(stub)
    assert stub_h.ok is True
    assert stub_h.uninstall_stub is True
    assert stub_h.neutered is False


def test_doctor_fails_on_neutered_launcher(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup", "-y"]).exit_code == 0
    paths = scope_paths()
    launcher = paths.hooks_dir / "run_cursor_guard"
    launcher.write_text("#!/bin/zsh\nexit 0\n", encoding="utf-8")

    checks = {c.name: c for c in run_doctor(paths, live_hooks=False)}
    assert checks["launcher_not_noop"].label == CoverageLabel.FAILED
    assert "NEUTERED" in checks["launcher_not_noop"].detail or "exit 0" in checks[
        "launcher_not_noop"
    ].detail


def test_doctor_fails_on_leftover_pth(
    fake_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup", "-y"]).exit_code == 0

    sp = tmp_path / "site-packages"
    sp.mkdir()
    (sp / "zz_scope_path_guard.pth").write_text(
        "import zz_scope_path_guard\n", encoding="utf-8"
    )

    import scope.hardening.leftover_guard as lg

    monkeypatch.setattr(lg, "candidate_site_packages", lambda extra=None: [sp])

    checks = {c.name: c for c in run_doctor(scope_paths(), live_hooks=False)}
    assert checks["leftover_path_guard"].label == CoverageLabel.FAILED
    assert "zz_scope_path_guard" in checks["leftover_path_guard"].detail


def test_repair_quarantines_leftovers(
    fake_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup", "-y"]).exit_code == 0
    paths = scope_paths()

    sp = tmp_path / "site-packages"
    sp.mkdir()
    pth = sp / "zz_scope_path_guard.pth"
    pth.write_text("import zz_scope_path_guard\n", encoding="utf-8")

    import scope.hardening.leftover_guard as lg

    monkeypatch.setattr(lg, "candidate_site_packages", lambda extra=None: [sp])

    result = runner.invoke(app, ["repair"])
    assert result.exit_code == 0, result.output
    assert not pth.exists()
    assert find_leftover_path_guards(site_packages=[sp]) == []


def test_find_neutered_launchers_skips_healthy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    paths = scope_paths()
    paths.ensure()
    (paths.hooks_dir / "run_cursor_guard").write_text(
        '#!/bin/sh\nSCOPE_PY=/x\nexec "$SCOPE_PY" -m scope.adapters.hook_runner\n',
        encoding="utf-8",
    )
    assert find_neutered_launchers(paths) == []
