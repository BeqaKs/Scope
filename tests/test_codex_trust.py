"""D033: Codex hook trust detection against fake HOME (never real ~/.codex)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from scope.adapters.codex.hooks_merge import SCOPE_MATCHER, merge_hooks, write_hooks
from scope.adapters.codex.trust import (
    CodexHookTrustStatus,
    compute_scope_hook_hash,
    hook_state_key,
    inspect_codex_hook_trust,
    version_for_identity,
)
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.labels import CoverageLabel
from scope.verification.doctor import run_doctor

runner = CliRunner()


def _write_hooks(home: Path, command: str, *, matcher: str = SCOPE_MATCHER) -> Path:
    hooks_path = home / ".codex" / "hooks.json"
    doc = merge_hooks(None, guard_command=command)
    # merge_hooks uses SCOPE_MATCHER; overwrite if caller wants a different matcher.
    doc["PreToolUse"][0]["matcher"] = matcher
    write_hooks(hooks_path, doc)
    return hooks_path


def _write_trust(config_path: Path, state_key: str, trusted_hash: str) -> None:
    config_path.parent.mkdir(parents=True, exist_ok=True)
    existing = config_path.read_text(encoding="utf-8") if config_path.is_file() else ""
    block = (
        f'\n[hooks.state."{state_key}"]\n'
        f'trusted_hash = "{trusted_hash}"\n'
        "enabled = true\n"
    )
    config_path.write_text(existing + block, encoding="utf-8")


def test_version_for_identity_stable_shape() -> None:
    identity = {
        "event_name": "pre_tool_use",
        "matcher": "Bash",
        "hooks": [
            {
                "type": "command",
                "command": "/tmp/run_codex_guard",
                "timeout": 600,
                "async": False,
            }
        ],
    }
    h1 = version_for_identity(identity)
    h2 = version_for_identity(identity)
    assert h1 == h2
    assert h1.startswith("sha256:")
    assert len(h1) == len("sha256:") + 64


def test_trust_untrusted_without_state(fake_home: Path) -> None:
    cmd = str(fake_home / ".scope" / "hooks" / "run_codex_guard")
    hooks_path = _write_hooks(fake_home, cmd)
    config_path = fake_home / ".codex" / "config.toml"
    config_path.write_text('model = "o3"\n', encoding="utf-8")
    report = inspect_codex_hook_trust(hooks_path=hooks_path, config_path=config_path)
    assert report.status == CodexHookTrustStatus.UNTRUSTED
    assert report.trusted_hash is None
    assert report.current_hash == compute_scope_hook_hash(
        command=cmd, matcher=SCOPE_MATCHER
    )
    assert not report.is_active


def test_trust_trusted_when_hash_matches(fake_home: Path) -> None:
    cmd = str(fake_home / ".scope" / "hooks" / "run_codex_guard")
    hooks_path = _write_hooks(fake_home, cmd)
    config_path = fake_home / ".codex" / "config.toml"
    config_path.write_text('model = "o3"\n', encoding="utf-8")
    current = compute_scope_hook_hash(command=cmd, matcher=SCOPE_MATCHER)
    key = hook_state_key(hooks_path.resolve(), 0, 0)
    _write_trust(config_path, key, current)
    report = inspect_codex_hook_trust(hooks_path=hooks_path, config_path=config_path)
    assert report.status == CodexHookTrustStatus.TRUSTED
    assert report.trusted_hash == current
    assert report.is_active


def test_trust_stale_after_hook_change(fake_home: Path) -> None:
    cmd = str(fake_home / ".scope" / "hooks" / "run_codex_guard")
    hooks_path = _write_hooks(fake_home, cmd, matcher="Bash|shell|Shell")
    config_path = fake_home / ".codex" / "config.toml"
    config_path.write_text('model = "o3"\n', encoding="utf-8")
    old_hash = compute_scope_hook_hash(command=cmd, matcher="Bash|shell|Shell")
    key = hook_state_key(hooks_path.resolve(), 0, 0)
    _write_trust(config_path, key, old_hash)

    # Simulate setup rewriting matcher (hook change → stale trust).
    _write_hooks(fake_home, cmd, matcher=SCOPE_MATCHER)
    report = inspect_codex_hook_trust(hooks_path=hooks_path, config_path=config_path)
    assert report.status == CodexHookTrustStatus.STALE
    assert report.trusted_hash == old_hash
    assert report.current_hash != old_hash
    assert not report.is_active


def test_doctor_and_status_fail_when_untrusted(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text(
        'sandbox_mode = "danger-full-access"\n', encoding="utf-8"
    )
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    paths = scope_paths()
    checks = {c.name: c for c in run_doctor(paths)}
    assert checks["codex_hook_trust"].label == CoverageLabel.FAILED
    assert "INACTIVE" in checks["codex_hook_trust"].detail

    st = runner.invoke(app, ["status"])
    assert st.exit_code == 0
    assert "failed" in st.stdout
    assert "INACTIVE" in st.stdout or "trusted_hash" in st.stdout

    doc = runner.invoke(app, ["doctor"])
    assert doc.exit_code == 1


def test_doctor_ok_when_trusted(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text(
        'sandbox_mode = "danger-full-access"\n', encoding="utf-8"
    )
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    paths = scope_paths()
    hooks_path = paths.home / ".codex" / "hooks.json"
    doc = json.loads(hooks_path.read_text(encoding="utf-8"))
    command = doc["PreToolUse"][0]["hooks"][0]["command"]
    matcher = doc["PreToolUse"][0]["matcher"]
    current = compute_scope_hook_hash(command=command, matcher=matcher)
    key = hook_state_key(hooks_path.resolve(), 0, 0)
    _write_trust(paths.home / ".codex" / "config.toml", key, current)

    checks = {c.name: c for c in run_doctor(paths)}
    assert checks["codex_hook_trust"].label == CoverageLabel.CONFIGURED_UNVERIFIED
    assert checks["codex_hook_trust"].detail.startswith("ok:")
    assert runner.invoke(app, ["doctor"]).exit_code == 0


def test_setup_prints_trust_next_steps(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    r = runner.invoke(app, ["setup", "--adapter", "codex"])
    assert r.exit_code == 0
    out = r.stdout
    assert "/hooks" in out
    assert "run_codex_guard" in out
    assert "Never use --dangerously-bypass-hook-trust" in out
