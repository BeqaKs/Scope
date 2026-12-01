import sys
from pathlib import Path

import pytest

from poc.macos_runner import PROFILE_TEMPLATE, render_profile, sandbox_exec_available


@pytest.mark.skipif(sys.platform != "darwin", reason="Seatbelt/sandbox-exec PoC is macOS-only; NOT YET VERIFIED ON macOS from Linux CI/lab")
def test_sandbox_exec_probes_on_macos(tmp_path: Path) -> None:
    from poc.fixture import make_fixture
    from poc.macos_runner import run_macos_probes

    ok, detail = sandbox_exec_available()
    assert ok, detail
    fx = make_fixture(base=tmp_path)
    proc = run_macos_probes(fx.workspace, fx.fake_key, fx.outside_dir)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "allow_workspace_write:PASS" in proc.stdout
    assert "deny_ssh_read:PASS" in proc.stdout
    assert "deny_outside_write:PASS" in proc.stdout


def test_profile_template_exists_and_renders() -> None:
    assert PROFILE_TEMPLATE.is_file()
    text = render_profile(Path("/tmp/ws"), Path("/tmp/fake/.ssh"), Path("/tmp/out"))
    assert "/tmp/ws" in text
    assert "/tmp/fake/.ssh" in text
    assert "__WORKSPACE__" not in text
