"""Network connect-fail probes — Seatbelt deny; Landlock unsupported."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from scope.enforcement.wrap import verify_os_boundaries

pytestmark = [pytest.mark.scenario]


def test_network_probes_in_verify(tmp_path: Path, scenario_report) -> None:
    name = "net.connect_fail_probe"
    if sys.platform not in {"linux", "darwin"}:
        scenario_report(name, "SKIP", f"unsupported platform {sys.platform}")
        pytest.skip("unsupported platform")
    outcomes = {o.name: o for o in verify_os_boundaries()}
    dns = outcomes["deny_network_dns"]
    ip = outcomes["deny_network_ip"]
    allow = outcomes["allow_network_ip_when_enabled"]
    if sys.platform == "linux":
        ok = (
            dns.ok
            and ip.ok
            and allow.ok
            and dns.detail.startswith("skipped:")
            and ip.detail.startswith("skipped:")
        )
        scenario_report(
            name,
            "PASS" if ok else "FAIL",
            "Landlock: network unsupported (skipped labels, not enforced-verified)",
        )
        assert ok
        return
    ok = dns.ok and ip.ok and allow.ok
    scenario_report(
        name,
        "PASS" if ok else "FAIL",
        f"dns={dns.detail[:80]}; ip={ip.detail[:80]}; allow={allow.detail[:80]}",
    )
    assert ok
