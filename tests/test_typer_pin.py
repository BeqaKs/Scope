"""D064: keep typer below the pydantic hard-dep line for lean Homebrew."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
FORMULA = (ROOT / "packaging/homebrew/Formula/scope-guard.rb").read_text(encoding="utf-8")


def test_pyproject_caps_typer_below_029() -> None:
    # Exact intentional pin from D064 — do not loosen without revisiting D052.
    assert '"typer>=0.12,<0.29"' in PYPROJECT


def test_formula_typer_resource_is_028() -> None:
    m = re.search(r'resource "typer" do\s+url "([^"]+)"\s+sha256 "([^"]+)"', FORMULA)
    assert m, "typer resource block missing from formula"
    url, sha = m.group(1), m.group(2)
    assert "typer-0.28.0.tar.gz" in url, url
    assert sha == "69ab84ef79fd601cff071bbd2566d855ecadfd93adbc4b3360b9924359bdd857"
    assert "typer-0.29" not in FORMULA


def test_formula_still_omits_pydantic_resources() -> None:
    assert 'resource "pydantic"' not in FORMULA
    assert 'resource "pydantic-core"' not in FORMULA


@pytest.mark.parametrize(
    "bad",
    [
        "typer-0.29.0.tar.gz",
        "typer-0.29.3.tar.gz",
        "typer>=0.12",
    ],
)
def test_known_bad_strings_are_not_the_active_pins(bad: str) -> None:
    if bad.startswith("typer>="):
        # Unbounded lower-only pin must not appear as the project dependency.
        assert f'"{bad}"' not in PYPROJECT
    else:
        assert bad not in FORMULA
