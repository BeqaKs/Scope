"""D051: uninstall leaves allow-only Cursor hook stubs (fake HOME)."""

from __future__ import annotations

import json
import stat
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from scope.adapters.cursor.apply import uninstall_cursor
from scope.adapters.cursor.runtime import (
    ALLOW_ONLY_HOOK_STUB,
    collect_registered_cursor_hook_paths,
    write_allow_only_hook_stubs,
)
from scope.cli.main import app
from scope.config.paths import scope_paths

runner = CliRunner()


def test_allow_stub_is_executable_and_allows(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    launcher = paths.hooks_dir / "run_cursor_guard"
    written = write_allow_only_hook_stubs([launcher])
    assert written == [launcher]
    assert launcher.is_file()
    mode = launcher.stat().st_mode & 0o777
    assert mode == 0o755, f"uninstall stub must be 0755, got {mode:04o}"
    proc = subprocess.run(
        [str(launcher)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    payload = json.loads(proc.stdout.strip())
    assert payload.get("permission") == "allow"
    assert payload["hookSpecificOutput"]["permissionDecision"] == "allow"
    assert ALLOW_ONLY_HOOK_STUB.splitlines()[0] == "#!/bin/sh"


def test_uninstall_stub_stays_0755_after_harden(fake_home: Path) -> None:
    """harden_scope_tree must not strip stub exec bits (D051 brick class)."""
    from scope.hardening.permissions import harden_scope_tree

    paths = scope_paths()
    paths.ensure()
    launcher = paths.hooks_dir / "run_cursor_guard"
    write_allow_only_hook_stubs([launcher])
    assert (launcher.stat().st_mode & 0o777) == 0o755
    harden_scope_tree(paths)
    assert (launcher.stat().st_mode & 0o777) == 0o755
    proc = subprocess.run([str(launcher)], check=False, capture_output=True, text=True)
    assert proc.returncode == 0


def test_uninstall_cursor_leaves_stub_after_runtime_gone(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    launcher = paths.hooks_dir / "run_cursor_guard"
    assert launcher.is_file()
    # Point hooks.json at the launcher the way Cursor Settings would.
    hooks = {
        "version": 1,
        "hooks": {
            "beforeShellExecution": [
                {"command": str(launcher), "failClosed": True},
            ]
        },
    }
    hooks_path = fake_home / ".cursor" / "hooks.json"
    if hooks_path.is_file():
        hooks_path.chmod(hooks_path.stat().st_mode | 0o600)
    hooks_path.write_text(json.dumps(hooks), encoding="utf-8")

    restored = uninstall_cursor(paths, restore=True)
    assert isinstance(restored, list)

    assert launcher.is_file()
    assert (launcher.stat().st_mode & 0o777) == 0o755
    text = launcher.read_text(encoding="utf-8")
    assert "allow-only" in text or "permissionDecision" in text
    assert "-m scope.adapters.cursor.guard" not in text
    # Runtime should be gone when no adapters remain, but stub stays.
    assert not (paths.scope_home / "runtime").exists()

    proc = subprocess.run([str(launcher)], check=False, capture_output=True, text=True)
    assert proc.returncode == 0
    assert "allow" in proc.stdout


def test_uninstall_cli_prints_restart_cursor_note(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    result = runner.invoke(app, ["uninstall", "-y", "--adapter", "cursor"])
    assert result.exit_code == 0, result.stdout + (result.stderr or "")
    assert "Restart Cursor to finish removing Scope." in result.stdout


def test_init_replaces_stub_with_real_guard(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    launcher = paths.hooks_dir / "run_cursor_guard"
    write_allow_only_hook_stubs([launcher])
    assert "permissionDecision" in launcher.read_text(encoding="utf-8")

    (fake_home / ".cursor").mkdir()
    result = runner.invoke(app, ["init", "-y", "--no-bar"])
    assert result.exit_code == 0, result.stdout + (result.stderr or "")
    text = launcher.read_text(encoding="utf-8")
    # Real launcher routes through hook_runner (D053); stub was allow-only.
    assert "scope.adapters.hook_runner" in text
    assert "scope.adapters.cursor.guard" in text  # documented target module
    assert "Scope uninstall stub" not in text
    assert "SCOPE_PY=" in text
    assert launcher.stat().st_mode & stat.S_IXUSR


def test_setup_replaces_stub_with_real_guard(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    launcher = paths.hooks_dir / "run_cursor_guard"
    write_allow_only_hook_stubs([launcher])
    assert "permissionDecision" in launcher.read_text(encoding="utf-8")

    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    text = launcher.read_text(encoding="utf-8")
    assert "scope.adapters.hook_runner" in text
    assert "scope.adapters.cursor.guard" in text
    assert "Scope uninstall stub" not in text
    assert "SCOPE_PY=" in text
    assert launcher.stat().st_mode & stat.S_IXUSR


def test_collect_registered_paths_from_hooks_json(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    launcher = paths.hooks_dir / "run_cursor_guard"
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (fake_home / ".cursor").mkdir()
    (fake_home / ".cursor" / "hooks.json").write_text(
        json.dumps(
            {
                "hooks": {
                    "beforeShellExecution": [
                        {"command": f"{launcher} --flag"},
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    found = collect_registered_cursor_hook_paths(paths)
    assert any(p.resolve() == launcher.resolve() for p in found)
