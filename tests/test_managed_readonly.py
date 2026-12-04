"""D065: managed hook files are owner-read-only after apply."""

from __future__ import annotations

from pathlib import Path

import pytest

from scope.adapters.cursor.hooks_merge import merge_hooks, write_json
from scope.hardening.managed_files import (
    MANAGED_READONLY_MODE,
    is_managed_readonly,
    managed_writable_problem,
    write_managed_text,
)


def test_write_managed_text_locks_0444(fake_home: Path) -> None:
    # Must live under an owned agent tree so chmod_guard allows lock.
    path = fake_home / ".cursor" / "hooks.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_managed_text(path, '{"version": 1}\n')
    assert is_managed_readonly(path)
    assert (path.stat().st_mode & 0o777) == MANAGED_READONLY_MODE
    assert managed_writable_problem(path) is None


def test_rewrite_unlocks_then_relocks(fake_home: Path) -> None:
    path = fake_home / ".cursor" / "hooks.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_managed_text(path, "one\n")
    write_managed_text(path, "two\n")
    assert path.read_text(encoding="utf-8") == "two\n"
    assert is_managed_readonly(path)


def test_cursor_write_json_is_readonly(fake_home: Path) -> None:
    path = fake_home / ".cursor" / "hooks.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = merge_hooks(None, guard_command="/tmp/run_cursor_guard")
    write_json(path, doc)
    assert is_managed_readonly(path)
    # OS denies overwrite without chmod (the live chr() bypass class).
    with pytest.raises(PermissionError):
        path.write_text("HACKED\n", encoding="utf-8")


def test_managed_writable_problem_detects_0600(fake_home: Path) -> None:
    path = fake_home / ".cursor" / "hooks.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}\n", encoding="utf-8")
    path.chmod(0o600)
    problem = managed_writable_problem(path)
    assert problem is not None
    assert "writable" in problem


def test_write_managed_refuses_cellar_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """chmod_guard: locking a Cellar-like path is refused (file stays writable)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    cellarish = tmp_path / "Cellar" / "python@3.14" / "bin" / "python3.14"
    cellarish.parent.mkdir(parents=True)
    write_managed_text(cellarish, "#!/bin/sh\n")
    # Write succeeded; lock was refused — must not be 0444.
    assert (cellarish.stat().st_mode & 0o222) != 0
