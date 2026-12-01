from pathlib import Path

from scope.adapters.cursor.guard import evaluate


def test_guard_denies_ssh(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_WRAP", raising=False)
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.chdir(tmp_path)
    out = evaluate({"file_path": str(home / ".ssh" / "id_rsa"), "command": ""})
    assert out["permission"] == "deny"


def test_guard_denies_destructive(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_WRAP", raising=False)
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.chdir(tmp_path)
    out = evaluate({"command": "rm -rf /"})
    assert out["permission"] == "deny"


def test_guard_allows_pytest(tmp_path: Path, monkeypatch) -> None:
    """Allow pytest when wrap is off.

    Mac-only failure on 9c6d337: ambient SCOPE_WRAP=1 leaked from live launcher
    testing into pytest, so this unwrapped command was denied by wrap mode.
    """
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_WRAP", raising=False)
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    monkeypatch.chdir(tmp_path)
    out = evaluate({"command": "pytest tests/test_hook.py"})
    assert out["permission"] == "allow"
    assert out.get("rule_id") != "shell.require_scope_run"


def test_guard_never_returns_ask(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_WRAP", raising=False)
    monkeypatch.setenv("SCOPE_PROFILE", "strict")
    monkeypatch.chdir(tmp_path)
    out = evaluate({"command": "echo hello"})
    assert out["permission"] in {"allow", "deny"}
    assert out["permission"] != "ask"
