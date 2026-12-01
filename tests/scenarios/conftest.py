"""Scenario helpers — print NAME:PASS/FAIL/SKIP:detail for each case."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "scenario: Phase 2 adversarial/edge scenario")


@pytest.fixture
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SCOPE_HOME", raising=False)
    os.environ["HOME"] = str(home)
    return home


def report(name: str, status: str, detail: str = "") -> None:
    """Emit the mandated scenario line for humans and Mac script capture."""
    safe = (detail or "").replace("\n", " ").strip()
    print(f"{name}:{status}:{safe}", flush=True)


@pytest.fixture
def scenario_report():
    return report
