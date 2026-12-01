"""D026: dedicated ~/.scope/runtime — lab coverage for base python without deps."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.runtime import (
    probe_hook_live,
    resolve_venv_base_python,
    runtime_python,
)
from scope.cli.main import app
from scope.config.paths import scope_paths

runner = CliRunner()


def test_resolve_venv_base_python_rejects_cellar_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stable shims are preferred; bare Cellar paths must not win."""
    base = resolve_venv_base_python()
    assert "/Cellar/" not in str(base)
    assert base.is_file()


def test_old_launcher_pattern_fails_closed_without_deps(tmp_path: Path) -> None:
    """Why the lab passed before: pytest used .venv (has pydantic) as sys.executable.

    Replicate Mac d659e0d: exec a venv-*base* style interpreter that has no
    pydantic, with PYTHONPATH=src only → ModuleNotFoundError / fail-closed.
    """
    empty = tmp_path / "bare-venv"
    # Prefer uv: Debian lab often lacks ensurepip for nested `python -m venv`.
    import shutil

    uv = shutil.which("uv")
    if uv:
        proc = subprocess.run(
            [uv, "venv", "--python", sys.executable, str(empty)],
            capture_output=True,
            text=True,
        )
    else:
        proc = subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(empty)],
            capture_output=True,
            text=True,
        )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    bare_py = empty / "bin" / "python"
    assert bare_py.is_file()
    missing = subprocess.run(
        [str(bare_py), "-c", "import pydantic"],
        capture_output=True,
        text=True,
    )
    assert missing.returncode != 0, "bare venv unexpectedly has pydantic"

    import scope as scope_pkg

    src_root = Path(scope_pkg.__file__).resolve().parent.parent
    assert (src_root / "scope").is_dir() or (src_root / "scope" / "__init__.py").is_file()
    # src layout: .../src/scope/__init__.py → parent.parent is src
    py_path = str(src_root)

    home = tmp_path / "home"
    home.mkdir()
    guard = Path(__file__).resolve().parents[1] / "src" / "scope" / "adapters" / "cursor" / "guard.py"
    if not guard.is_file():
        # Installed layout — copy module path from package
        guard = Path(scope_pkg.__file__).resolve().parent / "adapters" / "cursor" / "guard.py"
    assert guard.is_file()

    env = {
        "HOME": str(home),
        "PATH": "/usr/bin:/bin",
        "PYTHONPATH": py_path,
        "SCOPE_HOME": str(home / ".scope"),
        "SCOPE_PROFILE": "balanced",
        "SCOPE_WORKSPACE": str(tmp_path / "ws"),
        "LANG": "C.UTF-8",
    }
    (tmp_path / "ws").mkdir()
    (home / ".scope" / "logs").mkdir(parents=True)

    payload = json.dumps(
        {"command": "echo hi", "hook_event_name": "beforeShellExecution"}
    )
    run = subprocess.run(
        [str(bare_py), str(guard)],
        input=payload,
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    out = (run.stdout or "").strip()
    data = json.loads(out) if out else {}
    msg = str(data.get("user_message") or "")
    assert data.get("permission") == "deny"
    assert "hook failed closed" in msg.lower() or "ModuleNotFoundError" in (run.stderr or "")
    assert "pydantic" in (run.stderr or "") or "pydantic" in msg.lower() or "hook failed closed" in msg.lower()


def test_setup_runtime_survives_minimal_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    os.environ["HOME"] = str(home)

    result = runner.invoke(app, ["setup", "--wrap-shell"])
    assert result.exit_code == 0, result.stdout + result.stderr

    paths = scope_paths()
    rt = runtime_python(paths)
    assert rt.is_file()
    launcher = paths.hooks_dir / "run_cursor_guard"
    text = launcher.read_text(encoding="utf-8")
    assert "PYTHONPATH=" not in text
    assert "/Cellar/" not in text
    assert str(rt) in text

    # Runtime itself must import deps without ambient PYTHONPATH / project venv.
    check = subprocess.run(
        [
            str(rt),
            "-c",
            "import pydantic, scope; print('ok')",
        ],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8"},
        timeout=30,
    )
    assert check.returncode == 0, check.stderr
    assert "ok" in check.stdout

    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    ok, detail, decision = probe_hook_live(
        paths, workspace=ws, command="echo hi", wrap_shell=True
    )
    assert ok, detail
    assert decision.get("permission") == "deny"
