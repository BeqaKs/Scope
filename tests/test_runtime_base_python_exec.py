"""Base Python discovery: skip non-executable; friendly RuntimeInstallError."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from scope.adapters.cursor import runtime as rt
from scope.adapters.cursor.runtime import (
    RuntimeInstallError,
    _create_venv,
    resolve_venv_base_python,
)


def test_resolve_venv_base_python_skips_non_executable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-executable candidate is skipped; next executable wins."""
    # Avoid pytest's /var/folders tmp — is_cellar_or_ephemeral rejects those.
    base = Path("/tmp") / f"scope-base-py-{os.getpid()}"
    base.mkdir(parents=True, exist_ok=True)
    broken = base / "broken"
    broken.write_text("#!/bin/sh\necho broken\n", encoding="utf-8")
    assert not os.access(broken, os.X_OK)

    good = base / "good"
    good.write_text("#!/bin/sh\necho good\n", encoding="utf-8")
    good.chmod(0o755)
    assert os.access(good, os.X_OK)

    try:
        monkeypatch.setattr(rt.shutil, "which", lambda _n: str(broken))
        monkeypatch.setattr(rt.sys, "executable", str(good))
        monkeypatch.setattr(rt, "is_cellar_or_ephemeral", lambda _p: False)

        fixed = {
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/usr/bin/python3",
            "/bin/python3",
        }
        real_is_file = Path.is_file

        def is_file(self: Path) -> bool:
            s = str(self)
            if s in {str(broken), str(good)}:
                return True
            if s in fixed:
                return False
            return real_is_file(self)

        monkeypatch.setattr(Path, "is_file", is_file)

        seen: list[str] = []
        real_access = os.access

        def access_wrap(path: object, mode: int, *a: object, **k: object) -> bool:
            text = str(path)
            if text == str(broken):
                seen.append("broken")
                return False
            if text == str(good):
                seen.append("good")
                return True
            return bool(real_access(path, mode, *a, **k))

        monkeypatch.setattr(os, "access", access_wrap)

        chosen = resolve_venv_base_python()
        assert chosen == good
        assert "broken" in seen
        assert "good" in seen
    finally:
        broken.unlink(missing_ok=True)
        good.unlink(missing_ok=True)
        try:
            base.rmdir()
        except OSError:
            pass


def test_resolve_venv_base_python_all_broken_friendly_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When every candidate lacks +x, raise RuntimeInstallError (no traceback text)."""
    dead = tmp_path / "dead"
    dead.write_text("x\n", encoding="utf-8")

    monkeypatch.setattr(rt.shutil, "which", lambda _n: str(dead))
    monkeypatch.setattr(rt.sys, "executable", str(dead))

    fixed = [
        "/opt/homebrew/bin/python3",
        "/usr/local/bin/python3",
        "/usr/bin/python3",
        "/bin/python3",
        str(dead),
    ]

    real_is_file = Path.is_file

    def is_file(self: Path) -> bool:
        if str(self) in fixed:
            return True
        return real_is_file(self)

    monkeypatch.setattr(Path, "is_file", is_file)
    monkeypatch.setattr(os, "access", lambda *_a, **_k: False)
    # Even if ephemeral filter would also skip, X_OK is the gate under test.
    monkeypatch.setattr(rt, "is_cellar_or_ephemeral", lambda _p: False)

    with pytest.raises(RuntimeInstallError, match="scope doctor") as ei:
        resolve_venv_base_python()
    msg = str(ei.value)
    assert "usable base Python" in msg or "not executable" in msg.lower()
    assert "Cellar" in msg
    assert "traceback" not in msg.lower()


def test_create_venv_permission_error_becomes_runtime_install_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path / "noexec"
    base.write_text("#!/bin/sh\n", encoding="utf-8")
    root = tmp_path / "venv"
    monkeypatch.setattr(rt.shutil, "which", lambda _n: None)

    def boom(*_a: object, **_k: object) -> None:
        raise PermissionError(f"[Errno 13] Permission denied: '{base}'")

    monkeypatch.setattr(rt.subprocess, "run", boom)

    with pytest.raises(RuntimeInstallError, match="scope doctor") as ei:
        _create_venv(base, root)
    msg = str(ei.value)
    assert "Cannot create ~/.scope/runtime" in msg
    assert "do not chmod Homebrew Cellar" in msg
