"""Installed CLI (no source tree): use tool venv python; refuse stale runtime (D044)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from scope.adapters.cursor.runtime import (
    MODE_CLI_VENV,
    RuntimeInstallError,
    cli_version,
    effective_hook_python,
    ensure_runtime,
    read_runtime_stamp,
    runtime_cli_version_mismatch,
    runtime_dir,
    runtime_python,
    runtime_stamp_path,
    write_module_launcher,
)
from scope.config.paths import scope_paths


def _force_installed(monkeypatch) -> None:
    def no_tree() -> Path:
        raise RuntimeInstallError("no source tree")

    monkeypatch.setattr(
        "scope.adapters.cursor.runtime._project_root_for_install",
        no_tree,
    )


def test_installed_dist_uses_cli_venv_and_replaces_stale_runtime(
    fake_home: Path, monkeypatch
) -> None:
    paths = scope_paths()
    paths.ensure()
    _force_installed(monkeypatch)

    # Simulate leftover dedicated runtime from Scope 0.4.0.
    root = runtime_dir(paths)
    (root / "bin").mkdir(parents=True, exist_ok=True)
    stale_py = root / "bin" / "python"
    stale_py.write_text("#!/bin/sh\necho stale\n", encoding="utf-8")
    stale_py.chmod(0o755)
    runtime_stamp_path(paths).write_text(
        json.dumps(
            {
                "mode": "source_runtime",
                "scope_version": "0.4.0",
                "source_hash": "deadbeef",
                "python_version": "3.12.0",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    py = ensure_runtime(paths, rebuild=False)
    assert py.resolve() == Path(sys.executable).resolve()
    assert not stale_py.is_file()
    stamp = read_runtime_stamp(paths)
    assert stamp is not None
    assert stamp.get("mode") == MODE_CLI_VENV
    assert stamp.get("scope_version") == cli_version()
    assert effective_hook_python(paths) == py
    assert runtime_cli_version_mismatch(paths) is None

    py2 = ensure_runtime(paths, rebuild=False)
    assert py2 == py


def test_cli_venv_mismatch_warning(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    runtime_dir(paths).mkdir(parents=True, exist_ok=True)
    runtime_stamp_path(paths).write_text(
        json.dumps(
            {
                "mode": MODE_CLI_VENV,
                "scope_version": "0.4.0",
                "source_hash": "cli_venv:0.4.0",
                "python_version": "3.12.0",
                "python_path": str(Path(sys.executable).resolve()),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    msg = runtime_cli_version_mismatch(paths)
    assert msg is not None
    assert "0.4.0" in msg
    assert cli_version() in msg
    assert "rebuild-runtime" in msg


def test_write_launcher_uses_cli_python_when_installed(
    fake_home: Path, monkeypatch
) -> None:
    paths = scope_paths()
    paths.ensure()
    _force_installed(monkeypatch)

    launcher = write_module_launcher(
        paths,
        launcher_name="run_cursor_guard",
        module="scope.adapters.cursor.guard",
        profile_name="balanced",
        wrap_shell=False,
    )
    text = launcher.read_text(encoding="utf-8")
    # Launcher must exec the tool-venv shim (sys.executable), not a resolved /usr/bin.
    assert str(Path(sys.executable)) in text
    assert "CLI tool venv" in text
    # Must not point at a dedicated ~/.scope/runtime/bin/python copy.
    assert f"{paths.scope_home}/runtime/bin/python" not in text
    assert not runtime_python(paths).is_file()


def test_claude_live_probe_uses_cli_venv_python(fake_home: Path) -> None:
    """Regression: scope init --rebuild-runtime failed on Claude after Cursor
    switched to cli_venv and removed ~/.scope/runtime/bin/python."""
    from scope.adapters.claude_code.apply import _probe_claude_live

    paths = scope_paths()
    paths.ensure()
    paths.hooks_dir.mkdir(parents=True, exist_ok=True)
    (paths.hooks_dir / "run_claude_guard").write_text("#!/bin/sh\n", encoding="utf-8")

    # Stamp only — no dedicated runtime/bin/python (the post-D044 installed-dist layout).
    runtime_dir(paths).mkdir(parents=True, exist_ok=True)
    runtime_stamp_path(paths).write_text(
        json.dumps(
            {
                "mode": MODE_CLI_VENV,
                "scope_version": cli_version(),
                "source_hash": f"cli_venv:{cli_version()}",
                "python_version": "3.11.0",
                "python_path": str(Path(sys.executable)),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    assert not runtime_python(paths).is_file()
    assert effective_hook_python(paths) is not None

    ok, detail = _probe_claude_live(
        paths, workspace=fake_home / "proj", command="echo hi", wrap_shell=False
    )
    assert ok, detail
