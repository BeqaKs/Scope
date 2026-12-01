from pathlib import Path

from scope.adapters.cursor.guard import evaluate


def _project_home(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    """HOME plus a real project dir (cwd must not be an ancestor of HOME — D027)."""
    home = tmp_path / "home"
    proj = home / "proj"
    home.mkdir()
    proj.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_WRAP", raising=False)
    monkeypatch.delenv("SCOPE_WORKSPACE", raising=False)
    monkeypatch.chdir(proj)
    return home, proj


def test_guard_denies_ssh(tmp_path: Path, monkeypatch) -> None:
    home, proj = _project_home(tmp_path, monkeypatch)
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    out = evaluate(
        {
            "file_path": str(home / ".ssh" / "id_rsa"),
            "command": "",
            "workspace_roots": [str(proj)],
            "cwd": str(proj),
        }
    )
    assert out["permission"] == "deny"


def test_guard_denies_destructive(tmp_path: Path, monkeypatch) -> None:
    _home, proj = _project_home(tmp_path, monkeypatch)
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    out = evaluate(
        {
            "command": "rm -rf /",
            "workspace_roots": [str(proj)],
            "cwd": str(proj),
        }
    )
    assert out["permission"] == "deny"


def test_guard_allows_pytest(tmp_path: Path, monkeypatch) -> None:
    """Allow pytest when wrap is off.

    Mac-only failure on 9c6d337: ambient SCOPE_WRAP=1 leaked from live launcher
    testing into pytest, so this unwrapped command was denied by wrap mode.
    After D027: cwd must be a real project, not an ancestor of HOME.
    """
    _home, proj = _project_home(tmp_path, monkeypatch)
    monkeypatch.setenv("SCOPE_PROFILE", "balanced")
    out = evaluate(
        {
            "command": "pytest tests/test_hook.py",
            "workspace_roots": [str(proj)],
            "cwd": str(proj),
        }
    )
    assert out["permission"] == "allow"
    assert out.get("rule_id") != "shell.require_scope_run"
    assert out.get("rule_id") != "workspace.unsafe"


def test_guard_never_returns_ask(tmp_path: Path, monkeypatch) -> None:
    _home, proj = _project_home(tmp_path, monkeypatch)
    monkeypatch.setenv("SCOPE_PROFILE", "strict")
    out = evaluate(
        {
            "command": "echo hello",
            "workspace_roots": [str(proj)],
            "cwd": str(proj),
        }
    )
    assert out["permission"] in {"allow", "deny"}
    assert out["permission"] != "ask"
