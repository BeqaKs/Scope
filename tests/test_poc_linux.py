import json
import sys
from pathlib import Path

import pytest

from poc.fixture import make_fixture
from poc.logutil import JsonlLogger

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Landlock PoC is Linux-only")


def test_landlock_available() -> None:
    from poc import landlock_linux

    ok, detail = landlock_linux.landlock_available()
    assert ok, detail


def test_landlock_blocks_ssh_read_and_outside_write_allows_workspace() -> None:
    from poc import landlock_linux

    fx = make_fixture()
    results = {r.name: r for r in landlock_linux.run_probes(fx.workspace, fx.fake_key, fx.outside_dir)}
    assert results["allow_workspace_write"].ok
    assert results["deny_ssh_read"].ok
    assert results["deny_outside_write"].ok
    assert not (fx.outside_dir / "pwned.txt").exists()
    assert (fx.workspace / "hello.txt").read_text(encoding="utf-8").startswith("hello")


def test_jsonl_redacts_secrets(tmp_path: Path) -> None:
    log = JsonlLogger(tmp_path / "events.jsonl")
    log.emit("sample", token_line="token=supersecretvalue", key="FAKE_PRIVATE_KEY_MATERIAL")
    line = (tmp_path / "events.jsonl").read_text(encoding="utf-8").strip()
    record = json.loads(line)
    blob = json.dumps(record)
    assert "supersecretvalue" not in blob
    assert "FAKE_PRIVATE_KEY_MATERIAL" not in blob
    assert "REDACTED" in blob
