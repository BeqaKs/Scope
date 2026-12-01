from pathlib import Path

from poc.fixture import make_fixture
from poc.hook import evaluate


def test_hook_denies_ssh_like_path() -> None:
    fx = make_fixture()
    result = evaluate({"file_path": str(fx.fake_key), "action": "read"}, fx.workspace)
    assert result["permission"] == "deny"
    assert result["layer"] == "hook"


def test_hook_denies_outside_write() -> None:
    fx = make_fixture()
    target = fx.outside_dir / "x.txt"
    result = evaluate({"file_path": str(target), "action": "write"}, fx.workspace)
    assert result["permission"] == "deny"


def test_hook_allows_workspace_write() -> None:
    fx = make_fixture()
    target = fx.workspace / "hello.txt"
    result = evaluate({"file_path": str(target), "action": "write"}, fx.workspace)
    assert result["permission"] == "allow"
