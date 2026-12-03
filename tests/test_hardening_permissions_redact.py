"""D053: ~/.scope permissions + secret redaction (fake HOME)."""

from __future__ import annotations

import stat
from pathlib import Path

from typer.testing import CliRunner

from scope.activity.redact import redact_obj, redact_text
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.hardening.permissions import (
    DIR_MODE,
    FILE_MODE,
    harden_scope_tree,
    permission_problems,
)

runner = CliRunner()


def test_ensure_locks_scope_home_mode(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    mode = paths.scope_home.stat().st_mode & 0o777
    assert mode == DIR_MODE
    assert (paths.hooks_dir.stat().st_mode & 0o777) == DIR_MODE


def test_harden_and_permission_problems(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup"]).exit_code == 0
    paths = scope_paths()
    # Loosen state.json intentionally.
    paths.state_file.chmod(0o644)
    problems = permission_problems(paths)
    assert problems
    harden_scope_tree(paths)
    # state.json should be 0600 again; launchers executable for owner.
    assert (paths.state_file.stat().st_mode & 0o777) == FILE_MODE
    launcher = paths.hooks_dir / "run_cursor_guard"
    assert launcher.stat().st_mode & stat.S_IXUSR
    assert not permission_problems(paths) or all(
        "runtime" not in p for p in permission_problems(paths)
    )


def test_redact_tokens_keys_passwords_and_env(fake_home: Path) -> None:
    assert "[REDACTED]" in redact_text("password=hunter2")
    assert "[REDACTED]" in redact_text("OPENAI_API_KEY=sk-abc123")
    assert "[REDACTED]" in redact_text("GITHUB_TOKEN=ghp_xxx")
    assert "REDACTED" in redact_text("Authorization: Bearer abc.def.ghi")
    envish = "DATABASE_PASSWORD=supersecret\nOK=1\n"
    out = redact_text(envish)
    assert "supersecret" not in out
    assert "[REDACTED]" in out

    nested = redact_obj({"token": "secret-value", "note": "api_key=xyz", "n": 1})
    assert nested["token"] == "[REDACTED]"
    assert "xyz" not in nested["note"]
    assert nested["n"] == 1
