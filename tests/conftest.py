"""Shared session runtime so the suite does not build a venv per test."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path

import pytest

# Cleared every test so one scenario cannot leak wrap/profile into another.
_SCOPE_ENV_CLEAR = (
    "SCOPE_WRAP",
    "SCOPE_PROFILE",
    "SCOPE_HOME",
    "SCOPE_WORKSPACE",
    "SCOPE_ADAPTER",
    "SCOPE_PROBE",
    "SCOPE_BAR_APP",
    "SCOPE_BAR_SEARCH_PATHS",
)


def _build_runtime_template(home: Path) -> Path:
    from scope.adapters.cursor.runtime import ensure_runtime, runtime_dir
    from scope.config.paths import scope_paths

    saved = {
        "HOME": os.environ.get("HOME"),
        "SCOPE_HOME": os.environ.get("SCOPE_HOME"),
        "SCOPE_TEST_RUNTIME_TEMPLATE": os.environ.get("SCOPE_TEST_RUNTIME_TEMPLATE"),
    }
    os.environ["HOME"] = str(home)
    os.environ.pop("SCOPE_HOME", None)
    os.environ.pop("SCOPE_TEST_RUNTIME_TEMPLATE", None)
    try:
        paths = scope_paths(home=home)
        paths.ensure()
        ensure_runtime(paths, rebuild=True)
        root = runtime_dir(paths)
        assert (root / "bin" / "python").is_file()
        assert (root / ".scope-runtime.json").is_file()
        return root
    finally:
        if saved["HOME"] is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = saved["HOME"]
        if saved["SCOPE_HOME"] is None:
            os.environ.pop("SCOPE_HOME", None)
        else:
            os.environ["SCOPE_HOME"] = saved["SCOPE_HOME"]
        if saved["SCOPE_TEST_RUNTIME_TEMPLATE"] is None:
            os.environ.pop("SCOPE_TEST_RUNTIME_TEMPLATE", None)
        else:
            os.environ["SCOPE_TEST_RUNTIME_TEMPLATE"] = saved["SCOPE_TEST_RUNTIME_TEMPLATE"]


@pytest.fixture(scope="session")
def shared_runtime_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build one runtime venv for the session; tests seed from it via env.

    Under pytest-xdist, workers share ``getbasetemp().parent``; a file lock
    ensures only one worker builds the template.
    """
    basetemp = Path(tmp_path_factory.getbasetemp())
    # pytest-xdist: .../pytest-of-user/pytest-N/gwM  → share pytest-N parent.
    share_root = basetemp.parent if basetemp.name.startswith("gw") else basetemp
    ready = share_root / "scope-shared-runtime.ready"
    lock_path = share_root / "scope-shared-runtime.lock"
    lock_path.touch(exist_ok=True)

    with lock_path.open("a+b") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        if ready.is_file():
            root = Path(ready.read_text(encoding="utf-8").strip())
            if (root / "bin" / "python").is_file():
                os.environ["SCOPE_TEST_RUNTIME_TEMPLATE"] = str(root)
                return root
        home = share_root / "scope-shared-runtime-home"
        home.mkdir(parents=True, exist_ok=True)
        root = _build_runtime_template(home)
        ready.write_text(str(root) + "\n", encoding="utf-8")

    os.environ["SCOPE_TEST_RUNTIME_TEMPLATE"] = str(root)
    return root


@pytest.fixture
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolated HOME for adapter tests — never the developer's real home."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    os.environ["HOME"] = str(home)
    return home


@pytest.fixture(autouse=True)
def _clear_scope_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent SCOPE_* leakage across tests (e.g. SCOPE_WRAP from wrap scenarios)."""
    for key in _SCOPE_ENV_CLEAR:
        monkeypatch.delenv(key, raising=False)


@pytest.fixture(autouse=True)
def _isolate_scopebar_host_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never discover a real host ScopeBar (brew /Applications) during tests.

    Limits ``system_bar_locations`` to ``$HOME/Applications`` under the test
    fake home. Production defaults (Caskroom, ``/Applications``, …) stay in
    ``default_system_bar_locations`` and are unchanged when the env override
    is unset.
    """
    from scope.bar.client import APP_NAME
    from scope.config.paths import ScopePaths

    def _tmp_only(paths: ScopePaths) -> list[Path]:
        return [
            paths.home / "Applications" / APP_NAME,
            paths.home / "Applications" / "Scope Guard.app",
        ]

    monkeypatch.setattr("scope.bar.client.system_bar_locations", _tmp_only)


@pytest.fixture(autouse=True)
def _activate_shared_runtime_template(
    shared_runtime_template: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOPE_TEST_RUNTIME_TEMPLATE", str(shared_runtime_template))


def unlock_managed(path: Path) -> Path:
    """D065: Scope-owned hook configs are 0444 after apply — unlock before test edits."""
    from scope.hardening.managed_files import unlock_for_write

    unlock_for_write(path)
    return path
