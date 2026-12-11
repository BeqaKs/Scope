"""Install wizard — fake HOME only; never touches real agent configs."""

from __future__ import annotations

from io import StringIO
from pathlib import Path

from rich.console import Console
from typer.testing import CliRunner

from scope.adapters.base import AdapterId
from scope.cli.init_flow import DetectedAgent
from scope.cli.main import app
from scope.cli.wizard import (
    WizardPlan,
    build_noninteractive_plan,
    choose_adapters_multiselect,
    collect_env_checks,
    interactive_available,
    undo_steps_for,
)
from scope.config.paths import scope_paths
from scope.config.profiles import ProfileName
from scope.ui.render_wizard import (
    render_wizard_review,
    render_wizard_summary,
    render_wizard_welcome,
)

runner = CliRunner()


def _console(width: int = 100) -> tuple[Console, StringIO]:
    buf = StringIO()
    con = Console(
        file=buf,
        width=width,
        force_terminal=True,
        color_system="truecolor",
        emoji=False,
        highlight=False,
        record=True,
    )
    return con, buf


def test_env_checks_under_fake_home(fake_home: Path) -> None:
    paths = scope_paths()
    checks = collect_env_checks(paths)
    names = {c.name for c in checks}
    assert {"Python", "Platform", "Home", "Terminal"} <= names
    assert all(isinstance(c.ok, bool) for c in checks)
    home = next(c for c in checks if c.name == "Home")
    assert home.ok is True


def test_multiselect_yes_defaults(fake_home: Path) -> None:
    detected = [
        DetectedAgent(AdapterId.CURSOR, True, "c"),
        DetectedAgent(AdapterId.CLAUDE_CODE, False, "cl"),
        DetectedAgent(AdapterId.CODEX, True, "x"),
    ]
    assert choose_adapters_multiselect(detected, assume_yes=True) == [
        AdapterId.CURSOR,
        AdapterId.CODEX,
    ]


def test_multiselect_yes_empty_fallback(fake_home: Path) -> None:
    detected = [
        DetectedAgent(AdapterId.CURSOR, False, "c"),
        DetectedAgent(AdapterId.CLAUDE_CODE, False, "cl"),
        DetectedAgent(AdapterId.CODEX, False, "x"),
        DetectedAgent(AdapterId.KIRO, False, "k"),
    ]
    assert choose_adapters_multiselect(detected, assume_yes=True) == [
        AdapterId.CURSOR,
        AdapterId.CLAUDE_CODE,
        AdapterId.CODEX,
    ]


def test_noninteractive_plan_skips_trust_without_flag(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    (fake_home / ".codex").mkdir()
    paths = scope_paths()
    plan = build_noninteractive_plan(
        paths,
        profile=ProfileName.BALANCED,
        trust_codex_hooks=False,
        no_bar=True,
        wrap_shell=False,
        rebuild_runtime=False,
    )
    assert AdapterId.CURSOR in plan.adapters
    assert AdapterId.CODEX in plan.adapters
    assert plan.trust_codex is False
    assert plan.no_bar is True


def test_noninteractive_plan_trust_flag(fake_home: Path) -> None:
    (fake_home / ".codex").mkdir()
    paths = scope_paths()
    plan = build_noninteractive_plan(
        paths,
        profile=ProfileName.STRICT,
        trust_codex_hooks=True,
        no_bar=True,
        wrap_shell=False,
        rebuild_runtime=False,
    )
    assert plan.profile == ProfileName.STRICT
    assert plan.trust_codex is True


def test_init_non_interactive_alias(fake_home: Path) -> None:
    (fake_home / ".cursor").mkdir()
    r = runner.invoke(app, ["init", "--non-interactive", "--no-bar"])
    assert r.exit_code == 0, r.stdout + (r.stderr or "")
    assert "Detected agents" in r.stdout
    assert "REVIEW" in r.stdout.upper() or "Review" in r.stdout
    assert "UNDO" in r.stdout.upper() or "uninstall" in r.stdout
    assert (fake_home / ".cursor" / "hooks.json").is_file() or (
        fake_home / ".scope" / "hooks"
    ).is_dir()


def test_init_no_tty_without_yes_fails(fake_home: Path, monkeypatch) -> None:
    monkeypatch.setattr("scope.cli.wizard.interactive_available", lambda: False)
    r = runner.invoke(app, ["init", "--no-bar"])
    assert r.exit_code == 1
    out = (r.stdout or "") + (r.stderr or "")
    assert "--yes" in out or "--non-interactive" in out


def test_wizard_render_screens(fake_home: Path) -> None:
    paths = scope_paths()
    checks = collect_env_checks(paths)
    plan = WizardPlan(
        adapters=[AdapterId.CURSOR, AdapterId.CODEX],
        profile=ProfileName.BALANCED,
        trust_codex=True,
        launch_bar=True,
        login_bar=True,
        no_bar=False,
        env_checks=checks,
    )
    for width in (80, 100, 120):
        con, buf = _console(width)
        render_wizard_welcome(checks, console=con, width=width)
        render_wizard_review(plan, console=con, width=width)
        text = buf.getvalue()
        assert "SCOPE" in text
        assert "Environment" in text.upper() or "ENVIRONMENT" in text
        assert "Cursor" in text and "Codex" in text
        assert "balanced" in text
        assert "consent" in text.lower() or "trust" in text.lower()


def test_wizard_summary_undo(fake_home: Path) -> None:
    from scope.adapters.base import ApplyResult

    results = [
        ApplyResult(
            adapter=AdapterId.CURSOR,
            profile=ProfileName.BALANCED,
            backup_id="20260101T000000Z",
            wrote=[],
            notes=[],
            created_config_dir=False,
        )
    ]
    steps = undo_steps_for(results)
    assert any("uninstall" in s for s in steps)
    plan = WizardPlan(adapters=[AdapterId.CURSOR], profile=ProfileName.BALANCED)
    con, buf = _console(100)
    render_wizard_summary(
        plan, results, codex_trusted=False, verify_ok=True, console=con, width=100
    )
    text = buf.getvalue()
    assert "uninstall" in text
    assert "Cursor" in text


def test_interactive_available_callable() -> None:
    # Smoke: function exists and returns bool (value depends on runner TTY).
    assert isinstance(interactive_available(), bool)
