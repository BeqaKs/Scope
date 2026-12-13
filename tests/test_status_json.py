"""``scope status --json`` / ``scope doctor --json`` — fake HOME only."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.verification.status_json import doctor_payload, status_payload

runner = CliRunner()


def test_status_payload_and_cli_json(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    paths = scope_paths()
    payload = status_payload(paths)
    assert payload["version"]
    assert payload["home"] == str(fake_home)
    assert "rows" in payload
    assert "adapters" in payload
    assert "ok" in payload
    assert "any_inactive" in payload
    assert "agents" in payload

    result = runner.invoke(app, ["status", "--json"])
    # Exit 0 when no inactive/failed agents; else 1 (e.g. Codex untrusted).
    assert result.stdout.strip().startswith("{"), result.stdout + (result.stderr or "")
    parsed = json.loads(result.stdout)
    assert parsed["scope_home"] == str(paths.scope_home)
    assert isinstance(parsed["rows"], list)
    if parsed.get("ok"):
        assert result.exit_code == 0
    else:
        assert result.exit_code == 1


def test_doctor_payload_and_cli_json(fake_home: Path) -> None:
    paths = scope_paths()
    paths.ensure()
    payload = doctor_payload(paths)
    assert "checks" in payload
    assert "agents" in payload
    assert "ok" in payload
    assert "errors" in payload
    assert isinstance(payload["errors"], list)
    assert isinstance(payload["any_inactive"], bool)

    result = runner.invoke(app, ["doctor", "--json"])
    # Not installed → may exit 1 on failed checks; JSON still printed.
    assert result.stdout.strip().startswith("{")
    parsed = json.loads(result.stdout)
    assert "checks" in parsed
    assert "agents" in parsed
    assert "errors" in parsed
    names = {c["name"] for c in parsed["checks"]}
    assert "scope_install" in names
    if not parsed.get("ok"):
        assert parsed["failed_count"] == len(parsed["errors"])
        assert result.exit_code == 1


def test_doctor_agents_list_every_shipped_adapter(fake_home: Path) -> None:
    """ScopeBar reads doctor --json agents; omit nothing from the registry set."""
    from scope.adapters.base import AdapterId
    from scope.watch.protection import FILE_HOOK_AGENT_KEYS, protection_snapshot

    paths = scope_paths()
    paths.ensure()
    snap = protection_snapshot(paths)
    adapters = [a.adapter for a in snap.agents]
    # Core trio + every file-hook adapter (even when missing / not installed).
    expected = ["cursor", "claude", "codex", *FILE_HOOK_AGENT_KEYS]
    assert adapters == expected
    assert len(adapters) == 3 + len(FILE_HOOK_AGENT_KEYS)
    # Registry ships the same set (claude_code ↔ doctor key "claude").
    shipped = {a.value for a in AdapterId}
    doctor_keys = set(adapters) - {"claude"} | {"claude_code"}
    assert doctor_keys == shipped
    # Uninstalled → missing, not dropped (prevents ScopeBar hardcoding a subset).
    assert all(a.status in {"ok", "inactive", "missing", "failed"} for a in snap.agents)
    assert any(a.status == "missing" for a in snap.agents)

    payload = doctor_payload(paths)
    assert [a["adapter"] for a in payload["agents"]] == expected
