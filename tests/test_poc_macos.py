import os
import sys
from pathlib import Path

import pytest

from poc.macos_runner import (
    PROFILE_TEMPLATE,
    describe_returncode,
    realpath,
    render_profile,
    sandbox_exec_available,
)


@pytest.mark.skipif(
    sys.platform != "darwin",
    reason="Seatbelt/sandbox-exec PoC is macOS-only; NOT YET VERIFIED ON macOS from Linux CI/lab",
)
def test_sandbox_exec_probes_on_macos(tmp_path: Path) -> None:
    from poc.fixture import make_fixture
    from poc.macos_runner import run_macos_probes

    ok, detail = sandbox_exec_available()
    assert ok, detail
    fx = make_fixture(base=tmp_path)
    proc = run_macos_probes(fx.workspace, fx.fake_key, fx.outside_dir)
    assert proc.returncode == 0, (
        f"{describe_returncode(proc.returncode)}\n"
        f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}\n"
        f"profile={getattr(proc, 'scope_profile_path', None)}"
    )
    assert "allow_workspace_write:PASS" in proc.stdout
    assert "deny_ssh_read:PASS" in proc.stdout
    assert "deny_outside_write:PASS" in proc.stdout


def test_profile_template_exists_and_renders(tmp_path: Path) -> None:
    assert PROFILE_TEMPLATE.is_file()
    # Simulate macOS TMPDIR shape: /var -> elsewhere via symlink.
    var_link = tmp_path / "var"
    private_var = tmp_path / "private" / "var"
    private_var.mkdir(parents=True)
    var_link.symlink_to(private_var)

    ws = var_link / "folders" / "ws"
    ssh = var_link / "folders" / "fake" / ".ssh"
    out = var_link / "folders" / "out"
    ws.mkdir(parents=True)
    ssh.mkdir(parents=True)
    out.mkdir(parents=True)

    text = render_profile(ws, ssh, out)
    assert str(realpath(ws)) in text
    assert str(realpath(ssh)) in text
    assert str(realpath(out)) in text
    assert "__WORKSPACE__" not in text
    # Real path must go through the symlink target, not the /var-style alias.
    assert str(ws) != str(realpath(ws))
    assert str(realpath(ws)).startswith(str(private_var))
    assert "(allow file-read-metadata)" in text
    assert "(subpath \"/System/Volumes/Preboot/Cryptexes\")" in text
    assert "(subpath \"/System/Cryptexes\")" in text
    assert "(allow sysctl-read)" in text
    assert "(allow mach-lookup)" in text
    # Denies must appear after workspace allow (last match wins).
    allow_idx = text.index('(allow file-read* file-write* (subpath "')
    deny_idx = text.index("(deny file-read* (subpath ")
    assert allow_idx < deny_idx


def test_describe_returncode_signals() -> None:
    assert "SIGABRT" in describe_returncode(-6)
    assert describe_returncode(0) == "returncode=0"


def test_realpath_helper(tmp_path: Path) -> None:
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "alias"
    link.symlink_to(target)
    assert realpath(link / "x") == Path(os.path.realpath(str(link / "x")))
