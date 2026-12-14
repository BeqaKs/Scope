"""Install wizard — fake HOME only; never touches real agent configs."""

from __future__ import annotations

from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console
from typer.testing import CliRunner

from scope.adapters.base import AdapterId
from scope.cli.init_flow import DetectedAgent
from scope.cli.main import app
from scope.cli.wizard import (
    WizardPlan,
    _confirm,
    _select_profile,
    build_noninteractive_plan,
    choose_adapters_multiselect,
    collect_env_checks,
    collect_interactive_plan,
    interactive_available,
    undo_steps_for,
)
from scope.config.paths import scope_paths
from scope.config.profiles import Profile, ProfileName, list_profiles
from scope.ui.render_wizard import (
    render_wizard_review,
    render_wizard_summary,
    render_wizard_welcome,
)

runner = CliRunner()


def _scripted_prompt(answers: list[str]):
    """Return a typer.prompt stand-in that consumes scripted answers."""
    remaining = list(answers)

    def _prompt(text: str, default: object | None = None, **_kwargs: object) -> str:
        if not remaining:
            raise AssertionError(f"unexpected extra prompt: {text!r} (default={default!r})")
        return remaining.pop(0)

    return _prompt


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


def test_list_profiles_returns_profile_objects() -> None:
    """Regression anchor: wizard must use .name / .summary, not treat these as enums."""
    items = list_profiles()
    assert items
    assert all(isinstance(item, Profile) for item in items)
    assert all(isinstance(item.name, ProfileName) for item in items)


def test_select_profile_lists_presets_and_accepts_enter(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    # Enter → typer returns the default string (balanced = 1).
    monkeypatch.setattr("typer.prompt", _scripted_prompt(["1"]))
    chosen = _select_profile(assume_yes=False, profile=ProfileName.BALANCED)
    assert chosen is ProfileName.BALANCED
    out = capsys.readouterr().out
    assert "Policy preset:" in out
    assert "1) balanced (default)" in out
    assert "2) autonomous" in out
    assert "3) strict" in out
    assert "Normal development" in out


def test_select_profile_accepts_typed_name_and_number(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    monkeypatch.setattr("typer.prompt", _scripted_prompt(["strict"]))
    assert _select_profile(assume_yes=False, profile=ProfileName.BALANCED) is ProfileName.STRICT
    monkeypatch.setattr("typer.prompt", _scripted_prompt(["2"]))
    assert (
        _select_profile(assume_yes=False, profile=ProfileName.BALANCED)
        is ProfileName.AUTONOMOUS
    )


def test_select_profile_reprompts_on_bad_input(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    monkeypatch.setattr("typer.prompt", _scripted_prompt(["nope", "99", "balanced"]))
    chosen = _select_profile(assume_yes=False, profile=ProfileName.BALANCED)
    assert chosen is ProfileName.BALANCED
    out = capsys.readouterr().out
    assert out.count("Unrecognized choice") == 2


def test_select_profile_never_passes_profile_object_to_enum(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The crash Beqa hit: Profile(...) is not a valid ProfileName."""
    monkeypatch.setenv("SCOPE_PROBE", "1")
    monkeypatch.setattr("typer.prompt", _scripted_prompt([""]))
    chosen = _select_profile(assume_yes=False, profile=ProfileName.BALANCED)
    assert isinstance(chosen, ProfileName)
    assert chosen == ProfileName.BALANCED


def test_multiselect_scripted_numbers(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    detected = [
        DetectedAgent(AdapterId.CURSOR, True, "c"),
        DetectedAgent(AdapterId.CLAUDE_CODE, True, "cl"),
        DetectedAgent(AdapterId.CODEX, True, "x"),
        DetectedAgent(AdapterId.DEVIN, False, "d"),
        DetectedAgent(AdapterId.CLINE, False, "cn"),
        DetectedAgent(AdapterId.GEMINI_CLI, False, "g"),
        DetectedAgent(AdapterId.COPILOT, False, "cp"),
        DetectedAgent(AdapterId.KIRO, False, "k"),
    ]
    # Beqa's selection: 1,2,3,6,7
    monkeypatch.setattr("typer.prompt", _scripted_prompt(["1,2,3,6,7"]))
    chosen = choose_adapters_multiselect(detected, assume_yes=False)
    assert chosen == [
        AdapterId.CURSOR,
        AdapterId.CLAUDE_CODE,
        AdapterId.CODEX,
        AdapterId.GEMINI_CLI,
        AdapterId.COPILOT,
    ]


def test_confirm_accepts_enter_default_yes_and_no(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    monkeypatch.setattr("typer.prompt", _scripted_prompt(["y"]))
    assert _confirm("Continue?", default_yes=True, assume_yes=False) is True
    monkeypatch.setattr("typer.prompt", _scripted_prompt(["n"]))
    assert _confirm("Trust?", default_yes=False, assume_yes=False) is False
    monkeypatch.setattr("typer.prompt", _scripted_prompt([""]))
    assert _confirm("Apply?", default_yes=True, assume_yes=False) is True


def test_collect_interactive_plan_scripted_full_flow(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drive welcome → agents → preset → Codex trust → review under fake HOME."""
    monkeypatch.setenv("SCOPE_PROBE", "1")
    (fake_home / ".cursor").mkdir()
    (fake_home / ".claude").mkdir()
    (fake_home / ".codex").mkdir()
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    paths = scope_paths()

    monkeypatch.setattr("scope.bar.client.is_macos", lambda: False)

    # Continue; agents 1,2,3; preset Enter→default via "1"; Codex trust n; Apply y
    answers = ["y", "1,2,3", "1", "n", "y"]
    monkeypatch.setattr("typer.prompt", _scripted_prompt(answers))

    con, _ = _console(100)
    plan = collect_interactive_plan(
        paths,
        profile=ProfileName.BALANCED,
        trust_codex_hooks=False,
        no_bar=True,
        wrap_shell=False,
        rebuild_runtime=False,
        console=con,
    )
    assert plan is not None
    assert isinstance(plan.profile, ProfileName)
    assert plan.profile is ProfileName.BALANCED
    assert AdapterId.CURSOR in plan.adapters
    assert AdapterId.CLAUDE_CODE in plan.adapters
    assert AdapterId.CODEX in plan.adapters
    assert plan.trust_codex is False
    assert plan.no_bar is True


def test_collect_interactive_plan_preset_name_and_trust_yes(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCOPE_PROBE", "1")
    (fake_home / ".codex").mkdir()
    (fake_home / ".codex" / "config.toml").write_text("\n", encoding="utf-8")
    paths = scope_paths()
    monkeypatch.setattr("scope.bar.client.is_macos", lambda: False)

    # Continue; select Codex only; typed preset; trust yes; apply
    monkeypatch.setattr(
        "typer.prompt",
        _scripted_prompt(["y", "3", "strict", "y", "y"]),
    )
    con, _ = _console(100)
    plan = collect_interactive_plan(
        paths,
        profile=ProfileName.BALANCED,
        trust_codex_hooks=False,
        no_bar=True,
        wrap_shell=False,
        rebuild_runtime=False,
        console=con,
    )
    assert plan is not None
    assert plan.profile is ProfileName.STRICT
    assert plan.adapters == [AdapterId.CODEX]
    assert plan.trust_codex is True
