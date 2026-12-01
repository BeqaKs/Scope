import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.cli.main import app
from scope.config.manifest import strip_embedded_scope_markers
from scope.enforcement.wrap import verify_os_boundaries

runner = CliRunner()


@pytest.mark.skipif(sys.platform not in {"linux", "darwin"}, reason="OS wrap is linux/mac only")
def test_verify_os_boundaries_temp_fixture() -> None:
    outcomes = {o.name: o for o in verify_os_boundaries()}
    assert outcomes["allow_workspace_write"].ok, outcomes["allow_workspace_write"].detail
    assert outcomes["deny_ssh_read"].ok, outcomes["deny_ssh_read"].detail
    assert outcomes["deny_outside_write"].ok, outcomes["deny_outside_write"].detail
    assert outcomes["allow_login_rc_read"].ok, outcomes["allow_login_rc_read"].detail


def test_migrate_strips_embedded_markers() -> None:
    doc = {"type": "workspace_readwrite", "_scopeManaged": True, "_scopeManagedKeys": ["type"]}
    cleaned, keys = strip_embedded_scope_markers(doc)
    assert cleaned is not None
    assert "_scopeManaged" not in cleaned
    assert "_scopeManagedKeys" not in cleaned
    assert "type" in keys
    assert cleaned["type"] == "workspace_readwrite"


def test_setup_migrates_legacy_markers(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    cursor = home / ".cursor"
    cursor.mkdir()
    (cursor / "sandbox.json").write_text(
        json.dumps(
            {
                "type": "workspace_readonly",
                "_scopeManaged": True,
                "_scopeManagedKeys": ["type"],
                "keepMe": 1,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, ["setup"])
    assert result.exit_code == 0, result.stdout + result.stderr
    sandbox = json.loads((cursor / "sandbox.json").read_text(encoding="utf-8"))
    assert "_scopeManaged" not in sandbox
    assert sandbox.get("keepMe") == 1
    managed = json.loads((home / ".scope" / "managed" / "cursor_user.json").read_text(encoding="utf-8"))
    assert "type" in managed["sandbox_keys"]


def test_cli_verify(tmp_path: Path, monkeypatch) -> None:
    if sys.platform not in {"linux", "darwin"}:
        pytest.skip("OS wrap is linux/mac only")
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    result = runner.invoke(app, ["verify"])
    assert result.exit_code == 0, result.stdout + result.stderr
    assert "allow_workspace_write:PASS" in result.stdout
    assert "deny_ssh_read:PASS" in result.stdout
