"""Wrapped hints use non-login bash -c (no ~/.profile / .cargo/env noise)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scope.adapters.cursor.wrap_shell import build_scoped_command, is_properly_scoped
from scope.cli.main import app
from scope.enforcement.wrap import run_sandboxed

pytestmark = [pytest.mark.scenario]
runner = CliRunner()


def test_hint_uses_bash_c_not_login(fake_home: Path, scenario_report) -> None:
    name = "p3.wrap_hint_bash_c"
    assert runner.invoke(app, ["setup", "--wrap-shell"]).exit_code == 0
    ws = fake_home / "proj"
    ws.mkdir()
    hint = build_scoped_command("echo hi", workspace=ws, home=fake_home)
    ok = (
        "/bin/bash -c " in hint
        and "/bin/bash -lc " not in hint
        and is_properly_scoped(hint, workspace=ws, home=fake_home)
    )
    # Legacy -lc form still matches for compatibility.
    legacy = hint.replace("/bin/bash -c ", "/bin/bash -lc ")
    ok = ok and is_properly_scoped(legacy, workspace=ws, home=fake_home)
    scenario_report(name, "PASS" if ok else "FAIL", hint[:120])
    assert ok


def test_wrapped_stderr_no_profile_operation_not_permitted(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch, scenario_report
) -> None:
    name = "p3.wrap_no_profile_stderr_noise"
    if sys.platform not in {"linux", "darwin"}:
        scenario_report(name, "SKIP", f"platform {sys.platform}")
        pytest.skip("OS wrap")
    assert runner.invoke(app, ["setup", "--wrap-shell"]).exit_code == 0
    ws = fake_home / "proj"
    ws.mkdir()
    # Plant a noisy login profile like Beqa's ~/.profile → .cargo/env
    (fake_home / ".profile").write_text(
        'echo PROFILE_SOURCED >&2\n. "$HOME/.cargo/env"\n',
        encoding="utf-8",
    )
    cargo = fake_home / ".cargo"
    cargo.mkdir()
    (cargo / "env").write_text("export CARGO_HOME=1\n", encoding="utf-8")

    # Non-login path used by hints
    proc = run_sandboxed(
        ["/bin/bash", "-c", "echo hi"],
        workspace=ws,
        home=fake_home,
        cwd=ws,
    )
    err = proc.stderr or ""
    out = proc.stdout or ""
    ok = (
        proc.returncode == 0
        and "hi" in out
        and "PROFILE_SOURCED" not in err
        and ".profile" not in err
        and not (
            "Operation not permitted" in err
            and (".profile" in err or ".cargo/env" in err)
        )
    )
    # Contrast: login shell would source profile (may noise on darwin Seatbelt).
    login = run_sandboxed(
        ["/bin/bash", "-lc", "echo hi"],
        workspace=ws,
        home=fake_home,
        cwd=ws,
    )
    login_err = login.stderr or ""
    detail = f"c_err={err[:80]!r};lc_err={login_err[:80]!r}"
    scenario_report(name, "PASS" if ok else "FAIL", detail)
    assert ok
