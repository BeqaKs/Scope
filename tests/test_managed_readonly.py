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


def test_write_managed_text_locks_0444(tmp_path: Path) -> None:
    path = tmp_path / "hooks.json"
    write_managed_text(path, '{"version": 1}\n')
    assert is_managed_readonly(path)
    assert (path.stat().st_mode & 0o777) == MANAGED_READONLY_MODE
    assert managed_writable_problem(path) is None


def test_rewrite_unlocks_then_relocks(tmp_path: Path) -> None:
    path = tmp_path / "hooks.json"
    write_managed_text(path, "one\n")
    write_managed_text(path, "two\n")
    assert path.read_text(encoding="utf-8") == "two\n"
    assert is_managed_readonly(path)


def test_cursor_write_json_is_readonly(tmp_path: Path) -> None:
    path = tmp_path / "hooks.json"
    doc = merge_hooks(None, guard_command="/tmp/run_cursor_guard")
    write_json(path, doc)
    assert is_managed_readonly(path)
    # OS denies overwrite without chmod (the live chr() bypass class).
    with pytest.raises(PermissionError):
        path.write_text("HACKED\n", encoding="utf-8")


def test_managed_writable_problem_detects_0600(tmp_path: Path) -> None:
    path = tmp_path / "hooks.json"
    path.write_text("{}\n", encoding="utf-8")
    path.chmod(0o600)
    problem = managed_writable_problem(path)
    assert problem is not None
    assert "writable" in problem
