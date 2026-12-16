"""Public Homebrew asset rewriter (stable X.Y.Z browser download URLs)."""

from __future__ import annotations

import re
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

# Minimal private-API preamble matching the rc tap shape (stable packaging is
# already public after 1.0.0; seed this so the rewriter path stays covered).
_PRIVATE_FORMULA_BLOCK = """\
  # Private release sdist via GitHub API asset URL (browser download URLs 404 on
  # private repos). Token is optional at load time so uninstall/info/list work;
  # download still needs HOMEBREW_GITHUB_API_TOKEN (repo scope).
  github_api_token = ENV.fetch("HOMEBREW_GITHUB_API_TOKEN", nil)
  download_headers = ["Accept: application/octet-stream"]
  download_headers << "Authorization: Bearer #{github_api_token}" if github_api_token
  url "https://api.github.com/repos/BeqaKs/Scope/releases/assets/878466924",
      headers: download_headers
  version "1.0.0rc7"
  sha256 "be1e054195946e2af8c26fa022888a5de3847a7af678e554dc48b01c80b58ce5"
"""

_PRIVATE_CASK_BLOCK = """\
  version "1.0.0rc7"
  sha256 "23bf68dcd0ad18676cce12911d0b4613a98fee0f6b2c4085cc98f206f6b34cc3"

  # Private release zip via GitHub API asset URL (browser download URLs 404).
  # Asset id is for ScopeBar-1.0.0rc7.zip on tag brew-v1.0.0rc7.
  # Token optional at load time so uninstall/info/list work; download needs
  # HOMEBREW_GITHUB_API_TOKEN (repo scope).
  github_api_token = ENV.fetch("HOMEBREW_GITHUB_API_TOKEN", nil)
  download_headers = ["Accept: application/octet-stream"]
  download_headers << "Authorization: Bearer #{github_api_token}" if github_api_token
  url "https://api.github.com/repos/BeqaKs/Scope/releases/assets/878466914",
      header: download_headers
"""


def _seed_private_api_urls(formula: Path, cask: Path) -> None:
    ft = formula.read_text(encoding="utf-8")
    ft, n = re.subn(
        r"(?ms)^  # (?:Public|Private) Release sdist.*?\n"
        r"(?:  #.*\n)*"
        r"(?:  github_api_token = ENV\.fetch\([^\n]+\n"
        r"  download_headers = \[[^\n]+\n"
        r"  download_headers << [^\n]+\n)?"
        r'  url "[^"]+"(?:,\s*\n\s*headers: download_headers)?\n'
        r'  version "[^"]+"\n'
        r'  sha256 "[0-9a-f]{64}"\n',
        _PRIVATE_FORMULA_BLOCK,
        ft,
        count=1,
    )
    if n != 1 or "api.github.com" not in ft:
        raise AssertionError("failed to seed private formula url")
    formula.write_text(ft, encoding="utf-8")

    ct = cask.read_text(encoding="utf-8")
    ct, n = re.subn(
        r"(?ms)^  version \"[^\"]+\"\n"
        r'  sha256 "[0-9a-f]{64}"\n'
        r"(?:  # (?:Public|Private) Release zip.*?\n(?:  #.*\n)*)?"
        r"(?:  github_api_token = ENV\.fetch\([^\n]+\n"
        r"  download_headers = \[[^\n]+\n"
        r"  download_headers << [^\n]+\n)?"
        r'  url "[^"]+"(?:,\s*\n\s*header: download_headers)?\n',
        _PRIVATE_CASK_BLOCK + "\n",
        ct,
        count=1,
    )
    if n != 1 or "api.github.com" not in ct:
        raise AssertionError("failed to seed private cask url")
    cask.write_text(ct, encoding="utf-8")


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
    _seed_private_api_urls(formula, cask)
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


def test_public_assets_refreshes_already_public_urls(
    packaging_copies: tuple[Path, Path],
) -> None:
    formula, cask = packaging_copies
    assert "api.github.com" not in formula.read_text(encoding="utf-8")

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
    assert f'sha256 "{SDIST_SHA}"' in ft
    assert f'sha256 "{ZIP_SHA}"' in ct
    assert "api.github.com" not in ft
    assert "api.github.com" not in ct


def test_public_assets_accepts_rc_version(
    packaging_copies: tuple[Path, Path],
) -> None:
    formula, cask = packaging_copies
    proc = subprocess.run(
        [
            "bash",
            str(SCRIPT),
            "1.0.1rc1",
            "brew-v1.0.1rc1",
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
    assert 'version "1.0.1rc1"' in ft
    assert (
        'url "https://github.com/BeqaKs/Scope/releases/download/'
        'brew-v1.0.1rc1/scope_guard-1.0.1rc1.tar.gz"'
    ) in ft
    assert 'version "1.0.1rc1"' in ct
    assert (
        'url "https://github.com/BeqaKs/Scope/releases/download/'
        'brew-v1.0.1rc1/ScopeBar-1.0.1rc1.zip"'
    ) in ct


def test_public_assets_rejects_garbage_version(
    packaging_copies: tuple[Path, Path],
) -> None:
    formula, cask = packaging_copies
    proc = subprocess.run(
        [
            "bash",
            str(SCRIPT),
            "1.0.0-beta",
            "brew-v1.0.0-beta",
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
    assert "version must be" in proc.stderr.lower()
