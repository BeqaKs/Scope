"""D052: Homebrew Cellar → opt python for durable hooks."""

from __future__ import annotations

from pathlib import Path

import pytest

from scope.adapters.cursor.runtime import (
    RuntimeInstallError,
    _ensure_cli_venv_hook_python,
    cli_python,
    homebrew_opt_python,
    is_cellar_or_ephemeral,
)
from scope.config.paths import scope_paths


def test_homebrew_opt_python_rewrites_cellar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prefix = tmp_path / "opt" / "homebrew"
    formula = "scope-guard"
    version = "1.0.0rc4"
    cellar_py = prefix / "Cellar" / formula / version / "libexec" / "bin" / "python"
    opt_py = prefix / "opt" / formula / "libexec" / "bin" / "python"
    cellar_py.parent.mkdir(parents=True)
    opt_py.parent.mkdir(parents=True)
    cellar_py.write_text("#!/bin/sh\n", encoding="utf-8")
    cellar_py.chmod(0o755)
    # opt path is a symlink into Cellar (Homebrew layout)
    opt_py.symlink_to(cellar_py)

    monkeypatch.setenv("HOMEBREW_PREFIX", str(prefix))
    got = homebrew_opt_python(cellar_py)
    assert got == opt_py
    assert "/Cellar/" not in str(got)
    assert "/opt/scope-guard/" in str(got).replace("\\", "/")


def test_is_cellar_rejects_cellar_accepts_opt() -> None:
    assert (
        is_cellar_or_ephemeral(
            "/opt/homebrew/Cellar/scope-guard/1.0.0rc4/libexec/bin/python"
        )
        is True
    )
    assert is_cellar_or_ephemeral("/opt/homebrew/opt/scope-guard/libexec/bin/python") is False
    assert is_cellar_or_ephemeral("/usr/local/opt/scope-guard/libexec/bin/python") is False
    assert is_cellar_or_ephemeral("/var/folders/xx/tmp/python") is True


def test_cli_python_prefers_opt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prefix = tmp_path / "prefix"
    formula = "scope-guard"
    version = "1.0.0rc4"
    cellar_py = prefix / "Cellar" / formula / version / "libexec" / "bin" / "python"
    opt_py = prefix / "opt" / formula / "libexec" / "bin" / "python"
    cellar_py.parent.mkdir(parents=True)
    opt_py.parent.mkdir(parents=True)
    cellar_py.write_text("#!/bin/sh\n", encoding="utf-8")
    cellar_py.chmod(0o755)
    opt_py.symlink_to(cellar_py)

    monkeypatch.setenv("HOMEBREW_PREFIX", str(prefix))
    monkeypatch.setattr(
        "scope.adapters.cursor.runtime.sys.executable",
        str(cellar_py),
    )
    assert cli_python() == opt_py


def test_ensure_cli_venv_accepts_homebrew_opt(
    fake_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression for Beqa install: Cellar sys.executable must not fail closed."""
    prefix = tmp_path / "opt" / "homebrew"
    formula = "scope-guard"
    version = "1.0.0rc4"
    cellar_py = prefix / "Cellar" / formula / version / "libexec" / "bin" / "python"
    opt_py = prefix / "opt" / formula / "libexec" / "bin" / "python"
    cellar_py.parent.mkdir(parents=True)
    opt_py.parent.mkdir(parents=True)
    # Real interpreter so imports work — point both at current test python via symlink.
    import sys

    real = Path(sys.executable).resolve()
    cellar_py.symlink_to(real)
    opt_py.symlink_to(cellar_py)

    monkeypatch.setenv("HOMEBREW_PREFIX", str(prefix))
    monkeypatch.setattr(
        "scope.adapters.cursor.runtime.sys.executable",
        str(cellar_py),
    )
    monkeypatch.setattr(
        "scope.adapters.cursor.runtime._project_root_for_install",
        lambda: (_ for _ in ()).throw(RuntimeInstallError("no source tree")),
    )
    # Imports probe uses the rewritten opt path; scope must import from test env.
    monkeypatch.setattr(
        "scope.adapters.cursor.runtime._runtime_imports_ok",
        lambda py: (True, "1.0.0rc4"),
    )

    paths = scope_paths()
    paths.ensure()
    py = _ensure_cli_venv_hook_python(paths, rebuild=True)
    assert py == opt_py
    assert "/Cellar/" not in str(py)


def test_ensure_cli_venv_still_rejects_true_ephemeral(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ephemeral = Path("/var/folders/zz/pytest-fake/python")
    monkeypatch.setattr(
        "scope.adapters.cursor.runtime.sys.executable",
        str(ephemeral),
    )
    monkeypatch.setattr(
        "scope.adapters.cursor.runtime.homebrew_opt_python",
        lambda py: None,
    )
    paths = scope_paths()
    paths.ensure()
    with pytest.raises(RuntimeInstallError, match="ephemeral/Cellar"):
        _ensure_cli_venv_hook_python(paths, rebuild=True)
