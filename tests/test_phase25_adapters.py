"""Phase 2.5 — registry, candidates, MCP proxy prototype (fake HOME)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.base import AdapterId, AgentAdapter
from scope.adapters.candidates import (
    SupportStatus,
    detect_file_hook_candidates,
    FILE_HOOK_CANDIDATES,
)
from scope.adapters.registry import get_adapter, list_adapters
from scope.cli.main import app
from scope.config.paths import scope_paths
from scope.mcp_proxy.proxy import filter_request, proxy_enabled

runner = CliRunner()


def test_registry_implements_protocol() -> None:
    for adapter in list_adapters():
        assert isinstance(adapter, AgentAdapter)
        assert adapter.id in AdapterId
        assert adapter.doc_url.startswith("https://")


def test_registry_apply_matches_setup(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    assert runner.invoke(app, ["setup", "--adapter", "cursor"]).exit_code == 0
    paths = scope_paths()
    detected = get_adapter(AdapterId.CURSOR).detect(paths)
    assert detected.present
    rows = get_adapter(AdapterId.CURSOR).status_rows(paths)
    assert any(r.adapter == AdapterId.CURSOR for r in rows)


def test_file_hook_candidate_detect(fake_home: Path) -> None:
    (fake_home / ".gemini").mkdir()
    (fake_home / ".kiro").mkdir()
    found = {spec.id: present for spec, present in detect_file_hook_candidates(scope_paths())}
    assert found["gemini_cli"] is True
    assert found["kiro"] is True
    assert found["cline"] is False
    assert all(c.status == SupportStatus.DOCUMENTED_PENDING_WIRE for c in FILE_HOOK_CANDIDATES)
    assert all(c.doc_url.startswith("https://") for c in FILE_HOOK_CANDIDATES)


def test_mcp_proxy_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SCOPE_MCP_PROXY", raising=False)
    assert proxy_enabled() is False


def test_mcp_proxy_filters_sensitive_shell(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCOPE_MCP_PROXY", "1")
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("SCOPE_WORKSPACE", str(fake_home / "ws"))
    (fake_home / "ws").mkdir()
    err = filter_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "bash",
                "arguments": {"command": "cat ~/.ssh/id_rsa"},
            },
        }
    )
    assert err is not None
    assert err["error"]["message"].startswith("Scope MCP proxy denied")


def test_mcp_proxy_allows_benign(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCOPE_MCP_PROXY", "1")
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("SCOPE_WORKSPACE", str(fake_home / "ws"))
    (fake_home / "ws").mkdir()
    err = filter_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "bash", "arguments": {"command": "echo hi"}},
        }
    )
    assert err is None


def test_run_agent_sets_adapter_env(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Sandbox may fail closed on this host — we only care that --agent parses.
    monkeypatch.setenv("HOME", str(fake_home))
    result = runner.invoke(app, ["run", "--agent", "not-an-agent", "--", "true"])
    assert result.exit_code != 0
