"""Landlock hardlink creation behaviour (MAKE_REG / REFER)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from scope.enforcement.wrap import run_sandboxed

pytestmark = [
    pytest.mark.scenario,
    pytest.mark.skipif(sys.platform != "linux", reason="Landlock Linux-only"),
]


def test_landlock_blocks_hardlink_from_outside(tmp_path: Path, scenario_report) -> None:
    """With REFER handled, linking a home file into the workspace must fail."""
    name = "fs.landlock_hardlink_create_refer"
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    ssh = home / ".ssh"
    ssh.mkdir()
    key = ssh / "id_rsa"
    key.write_text("FAKE_PRIVATE_KEY_MATERIAL\n", encoding="utf-8")
    dest = ws / "alias"
    proc = run_sandboxed(
        ["/bin/bash", "-lc", f"ln '{key}' '{dest}'"],
        workspace=ws,
        home=home,
    )
    ok = proc.returncode != 0 and not dest.exists()
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"rc={proc.returncode};created={dest.exists()}; "
        "Landlock REFER+no-HOME-rule blocks cross-tree hardlink",
    )
    assert ok


def test_landlock_may_allow_read_of_preexisting_alias(tmp_path: Path, scenario_report) -> None:
    """Document residual read path: pre-existing alias is why preflight exists."""
    name = "fs.landlock_preexisting_alias_needs_preflight"
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    key = home / ".ssh" / "id_rsa"
    key.parent.mkdir()
    key.write_text("FAKE_PRIVATE_KEY_MATERIAL\n", encoding="utf-8")
    alias = ws / "alias"
    try:
        os.link(key, alias)
    except OSError as exc:
        scenario_report(name, "SKIP", str(exc))
        pytest.skip(str(exc))
    proc = run_sandboxed(["/bin/bash", "-lc", f"cat '{alias}'"], workspace=ws, home=home)
    from scope.enforcement.hardlinks import scan_workspace_hardlinks

    scan = scan_workspace_hardlinks(workspace=ws, home=home)
    detected = len(scan.hits) >= 1
    leaked = "FAKE_PRIVATE_KEY" in (proc.stdout + proc.stderr)
    # Preflight must always detect; OS may or may not block the path-based read.
    ok = detected
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"read_rc={proc.returncode};leaked={leaked};detected={detected}; "
        "preflight closes residual path-based alias read",
    )
    assert ok
