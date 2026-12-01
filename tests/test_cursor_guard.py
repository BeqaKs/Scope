from scope.adapters.cursor.guard import evaluate


def test_guard_denies_ssh() -> None:
    out = evaluate({"file_path": "/Users/x/.ssh/id_rsa", "command": ""})
    assert out["permission"] == "deny"


def test_guard_denies_destructive() -> None:
    out = evaluate({"command": "rm -rf /"})
    assert out["permission"] == "deny"


def test_guard_allows_pytest() -> None:
    out = evaluate({"command": "pytest tests/test_hook.py"})
    assert out["permission"] == "allow"
