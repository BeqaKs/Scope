"""Public Homebrew asset rewriter (stable X.Y.Z browser download URLs)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "homebrew_set_public_assets.sh"
FORMULA_SRC = ROOT / "packaging" / "homebrew" / "Formula" / "scope-guard.rb"
CASK_SRC = ROOT / "packaging" / "homebrew" / "Casks" / "scope-bar.rb"

SDIST_SHA = "a" * 64
ZIP_SHA = "b" * 64


@pytest.fixture
def packaging_copies(tmp_path: Path) -> tuple[Path, Path]:
    formula = tmp_path / "scope-guard.rb"
    cask = tmp_path / "scope-bar.rb"
    shutil.copy(FORMULA_SRC, formula)
    shutil.copy(CASK_SRC, cask)
    return formula, cask


def test_public_assets_rewrites_private_api_urls(
    packaging_copies: tuple[Path, Path],
) -> None:
    formula, cask = packaging_copies
    assert "api.github.com" in formula.read_text(encoding="utf-8")
    assert "HOMEBREW_GITHUB_API_TOKEN" in formula.read_text(encoding="utf-8")

    proc = subprocess.run(
        [
            "bash",
            str(SCRIPT),
            "1.0.0",
            "brew-v1.0.0",
            SDIST_SHA,
            ZIP_SHA,
            str(formula),
            str(cask),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout

    ft = formula.read_text(encoding="utf-8")
    ct = cask.read_text(encoding="utf-8")

    assert 'version "1.0.0"' in ft
    assert f'sha256 "{SDIST_SHA}"' in ft
    assert (
        'url "https://github.com/BeqaKs/Scope/releases/download/'
        'brew-v1.0.0/scope_guard-1.0.0.tar.gz"'
    ) in ft
    assert "api.github.com" not in ft
    assert "HOMEBREW_GITHUB_API_TOKEN" not in ft
    assert "download_headers" not in ft

    assert 'version "1.0.0"' in ct
    assert f'sha256 "{ZIP_SHA}"' in ct
    assert (
        'url "https://github.com/BeqaKs/Scope/releases/download/'
        'brew-v1.0.0/ScopeBar-1.0.0.zip"'
    ) in ct
    assert "api.github.com" not in ct
    assert "HOMEBREW_GITHUB_API_TOKEN" not in ct
    assert "download_headers" not in ct


def test_public_assets_rejects_rc_version(
    packaging_copies: tuple[Path, Path],
) -> None:
    formula, cask = packaging_copies
    proc = subprocess.run(
        [
            "bash",
            str(SCRIPT),
            "1.0.0rc9",
            "brew-v1.0.0rc9",
            SDIST_SHA,
            ZIP_SHA,
            str(formula),
            str(cask),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert "stable" in proc.stderr.lower()
