"""Codex config.toml merge — tighten only; preserve unrelated keys."""

from __future__ import annotations

from scope.adapters.codex.config_merge import (
    apply_profile_to_toml,
    read_string_setting,
    tighten_approval,
    tighten_sandbox,
)
from scope.config.profiles import ProfileName


def test_tighten_sandbox_never_loosens() -> None:
    assert tighten_sandbox("read-only", "workspace-write") == "read-only"
    assert tighten_sandbox("danger-full-access", "workspace-write") == "workspace-write"
    assert tighten_sandbox(None, "workspace-write") == "workspace-write"


def test_tighten_approval_never_to_never() -> None:
    assert tighten_approval("on-request", "never") == "on-request"
    assert tighten_approval("never", "on-request") == "on-request"
    assert tighten_approval("{ granular = {}}", "on-request") is None


def test_apply_preserves_comments_and_keys() -> None:
    text = (
        "# user comment\n"
        'model = "gpt-5"\n'
        'sandbox_mode = "danger-full-access"\n'
        'approval_policy = "never"\n'
        "allow_login_shell = false\n"
    )
    out, changed = apply_profile_to_toml(text, ProfileName.BALANCED)
    assert "user comment" in out
    assert 'model = "gpt-5"' in out
    assert "allow_login_shell = false" in out
    assert read_string_setting(out, "sandbox_mode") == "workspace-write"
    assert read_string_setting(out, "approval_policy") == "on-request"
    assert "sandbox_mode" in changed
    assert "approval_policy" in changed


def test_strict_targets_read_only() -> None:
    text = 'sandbox_mode = "workspace-write"\n'
    out, _ = apply_profile_to_toml(text, ProfileName.STRICT)
    assert read_string_setting(out, "sandbox_mode") == "read-only"


def test_does_not_loosen_read_only() -> None:
    text = 'sandbox_mode = "read-only"\napproval_policy = "on-request"\n'
    out, changed = apply_profile_to_toml(text, ProfileName.AUTONOMOUS)
    assert read_string_setting(out, "sandbox_mode") == "read-only"
    assert "sandbox_mode" not in changed
