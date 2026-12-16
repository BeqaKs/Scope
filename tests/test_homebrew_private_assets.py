"""Private Homebrew asset rewriter — accepts public browser download URLs."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "homebrew_set_private_assets.sh"
FORMULA_SRC = ROOT / "packaging" / "homebrew" / "Formula" / "scope-guard.rb"
CASK_SRC = ROOT / "packaging" / "homebrew" / "Casks" / "scope-bar.rb"

SDIST_SHA = "c" * 64
ZIP_SHA = "d" * 64
SDIST_ID = "123456789"
ZIP_ID = "987654321"


@pytest.fixture
def packaging_copies(tmp_path: Path) -> tuple[Path, Path]:
    formula = tmp_path / "scope-guard.rb"
    cask = tmp_path / "scope-bar.rb"
    shutil.copy(FORMULA_SRC, formula)
    shutil.copy(CASK_SRC, cask)
    return formula, cask


def test_private_assets_rewrites_public_download_urls(
    packaging_copies: tuple[Path, Path],
) -> None:
    formula, cask = packaging_copies
    assert "releases/download/" in formula.read_text(encoding="utf-8")
    assert "api.github.com" not in formula.read_text(encoding="utf-8")

    proc = subprocess.run(
        [
            "bash",
            str(SCRIPT),
            "1.0.1rc1",
            SDIST_ID,
            SDIST_SHA,
            ZIP_ID,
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

    assert 'version "1.0.1rc1"' in ft
    assert f'sha256 "{SDIST_SHA}"' in ft
    assert (
        f'url "https://api.github.com/repos/BeqaKs/Scope/releases/assets/{SDIST_ID}"'
        in ft
    )
    assert "releases/download/" not in ft

    assert 'version "1.0.1rc1"' in ct
    assert f'sha256 "{ZIP_SHA}"' in ct
    assert (
        f'url "https://api.github.com/repos/BeqaKs/Scope/releases/assets/{ZIP_ID}"'
        in ct
    )
    assert "releases/download/" not in ct
