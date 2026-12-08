"""Custom protect rules — parse/merge/policy/CLI/tamper (D071). Fake HOME only."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.activity.severity import Severity, classify_event
from scope.config.rules import (
    RULE_ID_BLOCK,
    RULE_ID_WARN,
    RulesError,
    add_protect_rule,
    custom_block_roots,
    expand_rule_path,
    global_rules_path,
    load_effective_rules,
    parse_rules_toml,
    path_matches_pattern,
    write_global_rules,
)
from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide
from scope.enforcement.seatbelt import render_profile
from scope.hardening.managed_files import is_managed_readonly


@pytest.fixture
def home_ws(fake_home: Path) -> tuple[Path, Path]:
    ws = fake_home / "proj"
    ws.mkdir()
    (fake_home / ".scope").mkdir()
    return fake_home, ws


def test_parse_valid_and_defaults(tmp_path: Path) -> None:
    text = """
[[protect]]
name = "Taxes"
paths = ["~/Documents/Taxes"]
"""
    rules = parse_rules_toml(text, path=tmp_path / "rules.toml", source="global")
    assert len(rules) == 1
    assert rules[0].action == "block"
    assert rules[0].ops == ("read", "write", "shell")


def test_parse_rejects_unknown_keys_and_bad_action(tmp_path: Path) -> None:
    path = tmp_path / "bad.toml"
    with pytest.raises(RulesError, match="unknown top-level"):
        parse_rules_toml("foo = 1\n", path=path, source="global")
    with pytest.raises(RulesError, match="action"):
        parse_rules_toml(
            '[[protect]]\nname="x"\npaths=["~/a"]\naction="maybe"\n',
            path=path,
            source="global",
        )


def test_mcp_unknown_mode_default_deny_and_allow(home_ws: tuple[Path, Path]) -> None:
    from scope.config.rules import load_mcp_unknown_mode

    home, ws = home_ws
    assert load_mcp_unknown_mode(home=home, workspace=ws) == "deny"
    g = global_rules_path(home)
    g.write_text('[mcp]\nunknown = "allow"\n', encoding="utf-8")
    assert load_mcp_unknown_mode(home=home, workspace=ws) == "allow"
    g.write_text('[mcp]\nunknown = "deny"\n', encoding="utf-8")
    assert load_mcp_unknown_mode(home=home, workspace=ws) == "deny"
    with pytest.raises(RulesError, match=r"\[mcp\]"):
        parse_rules_toml('[mcp]\nunknown = "ask"\n', path=g, source="global")


def test_invalid_file_fail_closed(home_ws: tuple[Path, Path]) -> None:
    home, ws = home_ws
    g = global_rules_path(home)
    g.parent.mkdir(parents=True, exist_ok=True)
    g.write_text("[[protect]]\nname = \n", encoding="utf-8")
    loaded = load_effective_rules(home=home, workspace=ws)
    assert loaded.global_error is not None
    assert "Invalid" in loaded.global_error or "rules file" in loaded.global_error.lower()
    assert loaded.rules == ()


def test_merge_repo_cannot_weaken_global(home_ws: tuple[Path, Path]) -> None:
    home, ws = home_ws
    write_global_rules(
        home,
        parse_rules_toml(
            '[[protect]]\nname="Client"\npaths=["~/Clients"]\naction="block"\n',
            path=Path("g"),
            source="global",
        ),
    )
    (ws / ".scope.toml").write_text(
        '[[protect]]\nname="Client"\npaths=["~/Clients"]\naction="warn"\nops=["read"]\n',
        encoding="utf-8",
    )
    loaded = load_effective_rules(home=home, workspace=ws)
    assert len(loaded.rules) == 1
    rule = loaded.rules[0]
    assert rule.action == "block"
    assert set(rule.ops) == {"read", "write", "shell"}


def test_path_glob_and_tilde(home_ws: tuple[Path, Path]) -> None:
    home, _ws = home_ws
    clients = home / "Clients" / "acme"
    clients.mkdir(parents=True)
    target = clients / "nda.pdf"
    target.write_text("x", encoding="utf-8")
    assert path_matches_pattern(target, "~/Clients/**", home=home)
    assert expand_rule_path("~/Clients/**", home=home).startswith(str(home.resolve()))


def test_symlink_escape_matches_realpath(home_ws: tuple[Path, Path]) -> None:
    home, ws = home_ws
    secret = home / "Secrets"
    secret.mkdir()
    (secret / "key").write_text("k", encoding="utf-8")
    link = ws / "alias"
    link.symlink_to(secret)
    write_global_rules(
        home,
        parse_rules_toml(
            '[[protect]]\nname="Secrets"\npaths=["~/Secrets"]\naction="block"\n',
            path=Path("g"),
            source="global",
        ),
    )
    decision = decide(
        Action(
            kind=ActionKind.READ_FILE,
            path=str(link / "key"),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert decision.effect == Effect.DENY
    assert decision.rule_id == RULE_ID_BLOCK
    assert decision.rule_name == "Secrets"


def test_policy_block_and_warn_ops(home_ws: tuple[Path, Path]) -> None:
    home, ws = home_ws
    taxes = home / "Documents" / "Taxes"
    taxes.mkdir(parents=True)
    (taxes / "2024.pdf").write_text("t", encoding="utf-8")
    write_global_rules(
        home,
        parse_rules_toml(
            """
[[protect]]
name = "Taxes"
paths = ["~/Documents/Taxes"]
action = "block"
ops = ["read", "write"]

[[protect]]
name = "Inbox"
paths = ["~/Inbox"]
action = "warn"
""",
            path=Path("g"),
            source="global",
        ),
    )
    (home / "Inbox").mkdir()
    deny = decide(
        Action(
            kind=ActionKind.READ_FILE,
            path=str(taxes / "2024.pdf"),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert deny.effect == Effect.DENY and deny.rule_id == RULE_ID_BLOCK

    # shell op not listed → custom block does not apply; built-in may still allow
    shell_ok = decide(
        Action(
            kind=ActionKind.SHELL,
            command="echo hi",
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert shell_ok.effect == Effect.ALLOW

    warn = decide(
        Action(
            kind=ActionKind.READ_FILE,
            path=str(home / "Inbox" / "x"),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert warn.effect == Effect.ALLOW
    assert warn.rule_id == RULE_ID_WARN
    assert warn.rule_name == "Inbox"


def test_shell_custom_block(home_ws: tuple[Path, Path]) -> None:
    home, ws = home_ws
    clients = home / "Clients"
    clients.mkdir()
    write_global_rules(
        home,
        parse_rules_toml(
            '[[protect]]\nname="Client"\npaths=["~/Clients"]\naction="block"\n',
            path=Path("g"),
            source="global",
        ),
    )
    decision = decide(
        Action(
            kind=ActionKind.SHELL,
            command=f"cat {clients}/note.txt",
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert decision.effect == Effect.DENY
    assert decision.rule_id == RULE_ID_BLOCK


def test_rules_toml_write_is_0444(home_ws: tuple[Path, Path]) -> None:
    home, _ws = home_ws
    add_protect_rule(
        home=home,
        workspace=None,
        path_pattern="~/Vault",
        name="Vault",
        action="block",
        repo=False,
    )
    path = global_rules_path(home)
    assert is_managed_readonly(path)
    assert (path.stat().st_mode & 0o777) == 0o444
    with pytest.raises(PermissionError):
        path.write_text("HACKED\n", encoding="utf-8")


def test_agent_cannot_write_rules_files(home_ws: tuple[Path, Path]) -> None:
    home, ws = home_ws
    g = global_rules_path(home)
    g.parent.mkdir(parents=True, exist_ok=True)
    g.write_text("# empty\n", encoding="utf-8")
    deny_g = decide(
        Action(
            kind=ActionKind.WRITE_FILE,
            path=str(g),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert deny_g.effect == Effect.DENY
    assert deny_g.rule_id == "fs.protected"

    repo = ws / ".scope.toml"
    deny_r = decide(
        Action(
            kind=ActionKind.WRITE_FILE,
            path=str(repo),
            workspace=ws,
            home=home,
        ),
        "balanced",
    )
    assert deny_r.effect == Effect.DENY
    assert deny_r.rule_id == "fs.protected"


def test_severity_custom_rules() -> None:
    block_sev, _ = classify_event(
        {"rule_id": RULE_ID_BLOCK, "permission": "deny", "type": "policy_decision"}
    )
    assert block_sev == Severity.HIGH
    warn_sev, _ = classify_event(
        {
            "rule_id": RULE_ID_WARN,
            "permission": "allow",
            "type": "policy_decision",
            "rule_name": "Inbox",
        }
    )
    assert warn_sev == Severity.MEDIUM


def test_seatbelt_includes_custom_block_roots(home_ws: tuple[Path, Path]) -> None:
    home, ws = home_ws
    vault = home / "Vault"
    vault.mkdir()
    write_global_rules(
        home,
        parse_rules_toml(
            '[[protect]]\nname="Vault"\npaths=["~/Vault"]\naction="block"\n',
            path=Path("g"),
            source="global",
        ),
    )
    roots = custom_block_roots(home=home, workspace=ws)
    assert any(r.resolve() == vault.resolve() for r in roots)
    profile = render_profile(
        workspace=ws, home=home, extra_deny_roots=roots
    )
    assert str(vault.resolve()) in profile
    assert "deny file-read*" in profile


def test_cli_protect_rules_check(home_ws: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    home, ws = home_ws
    monkeypatch.chdir(ws)
    from scope.cli.main import app

    runner = CliRunner()
    result = runner.invoke(
        app,
        ["protect", str(home / "Clients"), "--name", "Client files"],
        env={**os.environ, "HOME": str(home)},
    )
    assert result.exit_code == 0, result.output
    assert "Client files" in result.output

    listed = runner.invoke(app, ["rules"], env={**os.environ, "HOME": str(home)})
    assert listed.exit_code == 0, listed.output
    assert "Client files" in listed.output
    assert "global" in listed.output

    checked = runner.invoke(
        app,
        ["rules", "check", str(home / "Clients" / "x")],
        env={**os.environ, "HOME": str(home)},
    )
    assert checked.exit_code == 0, checked.output
    assert "block" in checked.output
    assert "Client files" in checked.output

    removed = runner.invoke(
        app,
        ["unprotect", "Client files", "--global"],
        env={**os.environ, "HOME": str(home)},
    )
    assert removed.exit_code == 0, removed.output


@pytest.mark.skipif(os.name == "nt", reason="casefold path tests for unix/mac")
def test_macos_casefold_match(home_ws: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    home, _ws = home_ws
    monkeypatch.setattr("scope.config.rules._casefold_enabled", lambda: True)
    target = home / "Clients" / "Acme"
    target.mkdir(parents=True)
    assert path_matches_pattern(target, "~/clients/**", home=home)


def test_doctor_reports_invalid_rules(home_ws: tuple[Path, Path]) -> None:
    home, ws = home_ws
    from scope.config.paths import scope_paths
    from scope.core.labels import CoverageLabel
    from scope.verification.doctor import run_doctor

    g = global_rules_path(home)
    g.write_text("not = [valid", encoding="utf-8")
    paths = scope_paths(home=home)
    checks = {c.name: c for c in run_doctor(paths, workspace=ws)}
    assert checks["custom_rules"].label == CoverageLabel.FAILED
