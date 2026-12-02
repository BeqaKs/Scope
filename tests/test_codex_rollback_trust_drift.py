"""D035: Codex rollback ignores Scope-owned hooks.state trust drift."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from scope.adapters.codex.config_merge import (
    hash_config_ignoring_scope_hook_trust,
    strip_scope_hook_trust_blocks,
)
from scope.adapters.codex.trust import hook_state_key
from scope.cli.main import app
from scope.config.paths import scope_paths

runner = CliRunner()


def _append_scope_trust(home: Path, *, trusted_hash: str = "sha256:deadbeef") -> str:
    hooks_path = (home / ".codex" / "hooks.json").resolve()
    key = hook_state_key(hooks_path, 0, 0)
    config = home / ".codex" / "config.toml"
    config.write_text(
        config.read_text(encoding="utf-8")
        + f'\n[hooks.state."{key}"]\n'
        + f'trusted_hash = "{trusted_hash}"\n'
        + "enabled = true\n",
        encoding="utf-8",
    )
    return key


def test_strip_removes_only_scope_prefix(fake_home: Path) -> None:
    hooks = fake_home / ".codex" / "hooks.json"
    hooks.parent.mkdir(parents=True)
    hooks.write_text("{}\n", encoding="utf-8")
    scope_key = hook_state_key(hooks.resolve(), 0, 0)
    other_key = f"{hooks.resolve()}:session_start:0:0"
    text = (
        'model = "o3"\n'
        f'[hooks.state."{scope_key}"]\n'
        'trusted_hash = "sha256:aaa"\n'
        "enabled = true\n"
        f'[hooks.state."{other_key}"]\n'
        'trusted_hash = "sha256:bbb"\n'
    )
    stripped = strip_scope_hook_trust_blocks(text, hooks)
    assert scope_key not in stripped
    assert other_key in stripped
    assert 'model = "o3"' in stripped


def test_rollback_allows_scope_hooks_state_drift(fake_home: Path) -> None:
    codex = fake_home / ".codex"
    codex.mkdir(parents=True)
    config = codex / "config.toml"
    original = '# keep\nmodel = "o3"\nsandbox_mode = "danger-full-access"\napproval_policy = "never"\n'
    config.write_text(original, encoding="utf-8")

    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    post_setup = config.read_text(encoding="utf-8")
    assert "hooks.state" not in post_setup

    _append_scope_trust(fake_home)
    assert "hooks.state" in config.read_text(encoding="utf-8")

    # Without D035 this would exit 2 (conflict).
    rb = runner.invoke(app, ["rollback", "--adapter", "codex"])
    assert rb.exit_code == 0, rb.stdout + (rb.stderr or "")
    assert config.read_bytes() == original.encode("utf-8")


def test_rollback_still_conflicts_on_user_edits(fake_home: Path) -> None:
    codex = fake_home / ".codex"
    codex.mkdir(parents=True)
    config = codex / "config.toml"
    config.write_text(
        'sandbox_mode = "danger-full-access"\napproval_policy = "never"\n',
        encoding="utf-8",
    )
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    _append_scope_trust(fake_home)
    # Top-level edit outside the Scope hooks.state table (keys after that
    # header are TOML-owned by the table and stripped with it).
    text = config.read_text(encoding="utf-8")
    config.write_text('model = "hax"\n' + text, encoding="utf-8")
    rb = runner.invoke(app, ["rollback", "--adapter", "codex"])
    assert rb.exit_code == 2
    assert "changed after Scope" in (rb.stderr or rb.stdout)

    rb_force = runner.invoke(app, ["rollback", "--adapter", "codex", "--force"])
    assert rb_force.exit_code == 0


def test_rollback_conflicts_on_other_hooks_state(fake_home: Path) -> None:
    codex = fake_home / ".codex"
    codex.mkdir(parents=True)
    config = codex / "config.toml"
    config.write_text('sandbox_mode = "danger-full-access"\n', encoding="utf-8")
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    # Non-Scope trust key (different event) is user drift.
    other = f"{(codex / 'hooks.json').resolve()}:session_start:0:0"
    config.write_text(
        config.read_text(encoding="utf-8")
        + f'\n[hooks.state."{other}"]\n'
        + 'trusted_hash = "sha256:other"\n',
        encoding="utf-8",
    )
    rb = runner.invoke(app, ["rollback", "--adapter", "codex"])
    assert rb.exit_code == 2


def test_hash_ignoring_trust_matches_post_setup(fake_home: Path) -> None:
    codex = fake_home / ".codex"
    codex.mkdir(parents=True)
    (codex / "config.toml").write_text('sandbox_mode = "danger-full-access"\n', encoding="utf-8")
    assert runner.invoke(app, ["setup", "--adapter", "codex"]).exit_code == 0
    paths = scope_paths()
    config = paths.home / ".codex" / "config.toml"
    hooks = paths.home / ".codex" / "hooks.json"
    baseline = config.read_text(encoding="utf-8")
    import hashlib

    expected = hashlib.sha256(baseline.encode("utf-8")).hexdigest()
    _append_scope_trust(paths.home)
    assert (
        hash_config_ignoring_scope_hook_trust(config.read_text(encoding="utf-8"), hooks)
        == expected
    )
