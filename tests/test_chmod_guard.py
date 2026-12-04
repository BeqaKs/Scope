"""chmod_guard: Scope must never chmod Cellar / system trees."""

from __future__ import annotations

from pathlib import Path

import pytest

from scope.config.paths import scope_paths
from scope.hardening.chmod_guard import (
    ChmodRefusedError,
    assert_scope_chmod_allowed,
    is_scope_chmod_allowed,
    safe_chmod,
)
from scope.hardening.managed_files import unlock_for_write


def test_chmod_allowed_under_scope_and_owned_configs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    paths = scope_paths()
    paths.ensure()

    assert is_scope_chmod_allowed(paths.hooks_dir / "run_cursor_guard", paths=paths)
    assert is_scope_chmod_allowed(home / ".cursor" / "hooks.json", paths=paths)
    assert is_scope_chmod_allowed(home / ".codex" / "hooks.json", paths=paths)
    assert is_scope_chmod_allowed(home / ".local" / "bin" / "scope-cursor-guard", paths=paths)


def test_chmod_refused_outside_owned_trees(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    paths = scope_paths()

    cellar = Path("/opt/homebrew/Cellar/python@3.14/3.14.6/bin/python3.14")
    assert not is_scope_chmod_allowed(cellar, paths=paths)
    with pytest.raises(ChmodRefusedError, match="refuses to chmod"):
        assert_scope_chmod_allowed(cellar, paths=paths)

    system_py = Path("/usr/bin/python3")
    assert not is_scope_chmod_allowed(system_py, paths=paths)

    # unlock_for_write must not raise, but must not chmod Cellar either.
    unlock_for_write(cellar)  # no-op / refused quietly


def test_safe_chmod_on_owned_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    paths = scope_paths()
    paths.ensure()
    target = paths.hooks_dir / "run_cursor_guard"
    target.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    safe_chmod(target, 0o755, paths=paths)
    assert (target.stat().st_mode & 0o777) == 0o755
