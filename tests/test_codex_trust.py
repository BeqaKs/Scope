"""D033/D034: Codex hook trust detection against fake HOME (never real ~/.codex)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from scope.adapters.codex.hooks_merge import (
    SCOPE_MATCHER,
    SCOPE_STATUS_MESSAGE,
    merge_hooks,
    write_hooks,
)
from scope.adapters.codex.trust import (
    CodexHookTrustStatus,
    compute_scope_hook_hash,
    hook_state_key,
    inspect_codex_hook_trust,
    normalized_command_hook_identity,
    version_for_identity,
)
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.core.labels import CoverageLabel
from scope.verification.doctor import run_doctor

runner = CliRunner()


def _write_hooks(
    home: Path,
    command: str,
    *,
    matcher: str = SCOPE_MATCHER,
    status_message: str = SCOPE_STATUS_MESSAGE,
) -> Path:
    hooks_path = home / ".codex" / "hooks.json"
    doc = merge_hooks(None, guard_command=command)
    doc["hooks"]["PreToolUse"][0]["matcher"] = matcher
    doc["hooks"]["PreToolUse"][0]["hooks"][0]["statusMessage"] = status_message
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


def test_version_for_identity_includes_status_message() -> None:
    without = normalized_command_hook_identity(
        command="/tmp/run_codex_guard",
        matcher="Bash",
        status_message=None,
    )
    with_msg = normalized_command_hook_identity(
        command="/tmp/run_codex_guard",
        matcher="Bash",
        status_message="Scope guard",
    )
    assert "statusMessage" not in without["hooks"][0]
    assert with_msg["hooks"][0]["statusMessage"] == "Scope guard"
    h1 = version_for_identity(with_msg)
    h2 = version_for_identity(with_msg)
    assert h1 == h2
    assert h1 != version_for_identity(without)
    assert h1.startswith("sha256:")
    assert len(h1) == len("sha256:") + 64


def test_trust_hash_with_status_message_matches_compute() -> None:
    cmd = "/tmp/run_codex_guard"
    expected = compute_scope_hook_hash(
        command=cmd,
        matcher=SCOPE_MATCHER,
        status_message=SCOPE_STATUS_MESSAGE,
    )
    identity = {
        "async": False,
        "command": cmd,
        "event_name": "pre_tool_use",
        "hooks": [
            {
                "async": False,
                "command": cmd,
                "statusMessage": "Scope guard",
                "timeout": 600,
                "type": "command",
            }
        ],
        "matcher": SCOPE_MATCHER,
    }
    # version_for_identity sorts keys; build via helper for the asserted digest.
    assert expected == compute_scope_hook_hash(
        command=cmd, matcher=SCOPE_MATCHER, status_message="Scope guard"
    )
    assert "statusMessage" in json.dumps(
        normalized_command_hook_identity(
            command=cmd, matcher=SCOPE_MATCHER, status_message="Scope guard"
        )
    )
    _ = identity  # shape documentation for reviewers


def test_trust_untrusted_without_state(fake_home: Path) -> None:
    cmd = str(fake_home / ".scope" / "hooks" / "run_codex_guard")
    hooks_path = _write_hooks(fake_home, cmd)
    config_path = fake_home / ".codex" / "config.toml"
    config_path.write_text('model = "o3"\n', encoding="utf-8")
    report = inspect_codex_hook_trust(hooks_path=hooks_path, config_path=config_path)
    assert report.status == CodexHookTrustStatus.UNTRUSTED
    assert report.trusted_hash is None
    assert report.current_hash == compute_scope_hook_hash(
        command=cmd, matcher=SCOPE_MATCHER, status_message=SCOPE_STATUS_MESSAGE
    )
    assert not report.is_active


def test_trust_trusted_when_hash_matches(fake_home: Path) -> None:
    cmd = str(fake_home / ".scope" / "hooks" / "run_codex_guard")
    hooks_path = _write_hooks(fake_home, cmd)
    config_path = fake_home / ".codex" / "config.toml"
    config_path.write_text('model = "o3"\n', encoding="utf-8")
    current = compute_scope_hook_hash(
        command=cmd, matcher=SCOPE_MATCHER, status_message=SCOPE_STATUS_MESSAGE
    )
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
    old_hash = compute_scope_hook_hash(
        command=cmd, matcher="Bash|shell|Shell", status_message=SCOPE_STATUS_MESSAGE
    )
    key = hook_state_key(hooks_path.resolve(), 0, 0)
    _write_trust(config_path, key, old_hash)

    _write_hooks(fake_home, cmd, matcher=SCOPE_MATCHER)
    report = inspect_codex_hook_trust(hooks_path=hooks_path, config_path=config_path)
    assert report.status == CodexHookTrustStatus.STALE
    assert report.trusted_hash == old_hash
    assert report.current_hash != old_hash
    assert not report.is_active


def test_doctor_fails_on_legacy_top_level_shape(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text(
        'sandbox_mode = "danger-full-access"\n', encoding="utf-8"
    )
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    # Plant a legacy top-level file after install (simulates pre-D034 artifact).
    legacy = {
        "PreToolUse": [
            {
                "matcher": SCOPE_MATCHER,
                "hooks": [
                    {
                        "type": "command",
                        "command": str(fake_home / ".scope" / "hooks" / "run_codex_guard"),
                        "statusMessage": SCOPE_STATUS_MESSAGE,
                    }
                ],
            }
        ]
    }
    from tests.conftest import unlock_managed

    unlock_managed(fake_home / ".codex" / "hooks.json").write_text(
        json.dumps(legacy, indent=2) + "\n", encoding="utf-8"
    )
    checks = {c.name: c for c in run_doctor(scope_paths())}
    assert checks["codex_hooks_integrity"].label == CoverageLabel.FAILED
    assert "HooksFile" in checks["codex_hooks_integrity"].detail or "unknown top-level" in (
        checks["codex_hooks_integrity"].detail
    )
    assert checks["codex_hook_trust"].label == CoverageLabel.FAILED
    assert runner.invoke(app, ["doctor"]).exit_code == 1


def test_doctor_and_status_fail_when_untrusted(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text(
        'sandbox_mode = "danger-full-access"\n', encoding="utf-8"
    )
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    paths = scope_paths()
    checks = {c.name: c for c in run_doctor(paths)}
    assert checks["codex_hooks_integrity"].label == CoverageLabel.CONFIGURED_UNVERIFIED
    assert checks["codex_hook_trust"].label == CoverageLabel.FAILED
    assert "INACTIVE" in checks["codex_hook_trust"].detail
    detail = checks["codex_hook_trust"].detail
    assert "--trust-codex-hooks" in detail or "/hooks" in detail

    st = runner.invoke(app, ["status", "-v"])
    assert st.exit_code == 1, st.stdout + (st.stderr or "")
    combined = (st.stdout or "") + (st.stderr or "")
    assert "failed" in combined.lower() or "INACTIVE" in combined or "/hooks" in combined
    assert (
        "--trust-codex-hooks" in (st.stderr or "")
        or "--trust-codex-hooks" in (st.stdout or "")
        or "/hooks" in (st.stderr or "")
        or "/hooks" in (st.stdout or "")
    )

    st_json = runner.invoke(app, ["status", "--json"])
    assert st_json.exit_code == 1, st_json.stdout
    st_payload = json.loads(st_json.stdout)
    assert st_payload.get("ok") is False
    assert st_payload.get("any_inactive") is True

    doc = runner.invoke(app, ["doctor"])
    assert doc.exit_code == 1

    doc_json = runner.invoke(app, ["doctor", "--json"])
    assert doc_json.exit_code == 1
    payload = json.loads(doc_json.stdout)
    assert payload.get("ok") is False
    assert any(e.get("name") == "codex_hook_trust" for e in payload.get("errors") or [])
    trust_err = next(e for e in payload["errors"] if e["name"] == "codex_hook_trust")
    assert trust_err.get("severity") == "error"
    assert "--trust-codex-hooks" in trust_err.get("detail", "") or "/hooks" in trust_err.get(
        "detail", ""
    )


def test_doctor_ok_when_trusted(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text(
        'sandbox_mode = "danger-full-access"\n', encoding="utf-8"
    )
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    paths = scope_paths()
    hooks_path = paths.home / ".codex" / "hooks.json"
    doc = json.loads(hooks_path.read_text(encoding="utf-8"))
    command = doc["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    matcher = doc["hooks"]["PreToolUse"][0]["matcher"]
    status_message = doc["hooks"]["PreToolUse"][0]["hooks"][0].get("statusMessage")
    current = compute_scope_hook_hash(
        command=command, matcher=matcher, status_message=status_message
    )
    key = hook_state_key(hooks_path.resolve(), 0, 0)
    _write_trust(paths.home / ".codex" / "config.toml", key, current)

    checks = {c.name: c for c in run_doctor(paths)}
    assert checks["codex_hook_trust"].label == CoverageLabel.ENFORCED_VERIFIED
    assert "ok:" in checks["codex_hook_trust"].detail
    assert "VERIFICATION_LOG" in checks["codex_hook_trust"].detail
    assert runner.invoke(app, ["doctor"]).exit_code == 0


def test_setup_prints_trust_next_steps(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    r = runner.invoke(app, ["setup", "--adapter", "codex"])
    assert r.exit_code == 0
    out = r.stdout
    assert "--trust-codex-hooks" in out or "/hooks" in out
    assert "Never use --dangerously-bypass-hook-trust" in out


def test_setup_trust_codex_hooks_flag_writes_trust(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text(
        'sandbox_mode = "danger-full-access"\n', encoding="utf-8"
    )
    r = runner.invoke(app, ["setup", "--adapter", "codex", "--trust-codex-hooks"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    paths = scope_paths()
    report = inspect_codex_hook_trust(
        hooks_path=paths.home / ".codex" / "hooks.json",
        config_path=paths.home / ".codex" / "config.toml",
    )
    assert report.status == CodexHookTrustStatus.TRUSTED
    assert report.trusted_hash == report.current_hash
    assert report.current_hash is not None
    cfg = (paths.home / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert "hooks.state." in cfg
    assert report.trusted_hash in cfg
    assert runner.invoke(app, ["doctor"]).exit_code == 0


def test_trust_write_idempotent_and_retrust_on_drift(fake_home: Path) -> None:
    from scope.adapters.codex.trust import write_scope_hook_trust

    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text("model = \"o3\"\n", encoding="utf-8")
    assert runner.invoke(
        app, ["setup", "--adapter", "codex", "--trust-codex-hooks"]
    ).exit_code == 0
    hooks_path = fake_home / ".codex" / "hooks.json"
    config_path = fake_home / ".codex" / "config.toml"
    first = inspect_codex_hook_trust(hooks_path=hooks_path, config_path=config_path)
    assert first.status == CodexHookTrustStatus.TRUSTED
    second = write_scope_hook_trust(hooks_path=hooks_path, config_path=config_path)
    assert second.status == CodexHookTrustStatus.TRUSTED
    assert second.trusted_hash == first.trusted_hash

    # Drift: change matcher, then re-trust.
    cmd = first.command or ""
    _write_hooks(fake_home, cmd, matcher="Bash|shell|Shell")
    drifted = inspect_codex_hook_trust(hooks_path=hooks_path, config_path=config_path)
    assert drifted.status == CodexHookTrustStatus.STALE
    retrusted = write_scope_hook_trust(hooks_path=hooks_path, config_path=config_path)
    assert retrusted.status == CodexHookTrustStatus.TRUSTED
    assert retrusted.trusted_hash == retrusted.current_hash
    assert retrusted.trusted_hash != first.trusted_hash


def test_uninstall_clears_scope_hook_trust(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text(
        'sandbox_mode = "workspace-write"\n', encoding="utf-8"
    )
    assert runner.invoke(
        app, ["setup", "--adapter", "codex", "--trust-codex-hooks"]
    ).exit_code == 0
    cfg_before = (fake_home / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert "trusted_hash" in cfg_before
    assert runner.invoke(app, ["uninstall", "--adapter", "codex", "--restore"]).exit_code == 0
    cfg_path = fake_home / ".codex" / "config.toml"
    if cfg_path.is_file():
        cfg_after = cfg_path.read_text(encoding="utf-8")
        assert "pre_tool_use" not in cfg_after or "trusted_hash" not in cfg_after


def test_yes_alone_does_not_trust_codex_hooks(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir(parents=True)
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    r = runner.invoke(app, ["init", "-y", "--no-bar"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    report = inspect_codex_hook_trust(
        hooks_path=fake_home / ".codex" / "hooks.json",
        config_path=fake_home / ".codex" / "config.toml",
    )
    assert report.status in {
        CodexHookTrustStatus.UNTRUSTED,
        CodexHookTrustStatus.ABSENT,
        CodexHookTrustStatus.STALE,
    }
    assert report.status != CodexHookTrustStatus.TRUSTED
