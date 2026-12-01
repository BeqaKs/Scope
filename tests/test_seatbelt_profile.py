"""Seatbelt profile must parse on darwin; never treat unbound ops as denies."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from scope.enforcement.seatbelt import (
    SeatbeltProfileError,
    clear_process_info_cache,
    is_profile_load_failure,
    process_info_allow_lines,
    render_profile,
)
from scope.enforcement.wrap import run_sandboxed


def test_is_profile_load_failure_detects_unbound_and_65() -> None:
    assert is_profile_load_failure(returncode=65, stderr="", stdout="")
    assert is_profile_load_failure(
        returncode=1, stderr="sandbox-exec: unbound variable: process-info-pidpath"
    )
    assert not is_profile_load_failure(returncode=1, stderr="Operation not permitted")
    assert not is_profile_load_failure(returncode=0, stderr="")


def test_process_info_allows_omit_known_bad_defaults() -> None:
    clear_process_info_cache()
    # On Linux (no sandbox-exec) we emit the safe default set without pidpath/pidrusage.
    if sys.platform != "darwin":
        text = process_info_allow_lines(force_refresh=True)
        assert "process-info-pidpath" not in text
        assert "process-info-pidrusage" not in text
        assert "process-info-pidinfo" in text


@pytest.mark.skipif(sys.platform != "darwin", reason="sandbox-exec is macOS-only")
def test_rendered_profile_parses_on_darwin(tmp_path: Path) -> None:
    clear_process_info_cache()
    home = tmp_path / "home"
    ws = home / "proj"
    home.mkdir()
    ws.mkdir()
    profile = render_profile(workspace=ws, home=home)
    allows = process_info_allow_lines()
    # Dropped-by-probe ops must not appear in the rendered profile.
    for op in ("process-info-pidpath", "process-info-pidrusage"):
        if op not in allows:
            assert f"(allow {op})" not in profile
    with tempfile.NamedTemporaryFile("w", suffix=".sb", delete=False, encoding="utf-8") as fh:
        fh.write(profile)
        path = fh.name
    try:
        proc = subprocess.run(
            ["sandbox-exec", "-f", path, "/usr/bin/true"],
            capture_output=True,
            text=True,
            timeout=30,
        )
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    assert not is_profile_load_failure(
        returncode=proc.returncode, stderr=proc.stderr or "", stdout=proc.stdout or ""
    ), (proc.stderr or proc.stdout)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)


@pytest.mark.skipif(sys.platform != "darwin", reason="sandbox-exec is macOS-only")
def test_run_sandboxed_raises_on_profile_load_failure(tmp_path: Path, monkeypatch) -> None:
    """Inject an unbound op into the rendered profile → SeatbeltProfileError, not a deny."""
    home = tmp_path / "home"
    ws = home / "proj"
    home.mkdir()
    ws.mkdir()

    import scope.enforcement.seatbelt as sb

    real_render = sb.render_profile

    def broken_render(**kwargs):
        return real_render(**kwargs) + "\n(allow process-info-scope-not-a-real-op)\n"

    monkeypatch.setattr(sb, "render_profile", broken_render)
    with pytest.raises(SeatbeltProfileError):
        run_sandboxed(["/usr/bin/true"], workspace=ws, home=home)
