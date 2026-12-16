"""next_brew_version.sh — never regress below latest stable brew-v* tag."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "next_brew_version.sh"


def _run(repo: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("GIT_DIR", None)
    script = repo / "scripts" / "next_brew_version.sh"
    return subprocess.run(
        ["bash", str(script), *extra],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def brew_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Beqa")
    _git(repo, "config", "user.email", "91750923+BeqaKs@users.noreply.github.com")
    (repo / "README").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "README")
    _git(repo, "commit", "-m", "init")
    scripts = repo / "scripts"
    scripts.mkdir()
    shutil.copy(SCRIPT, scripts / "next_brew_version.sh")
    (scripts / "next_brew_version.sh").chmod(0o755)
    # No `origin` remote — ls-remote is a no-op so only local tags count.
    return repo


def test_first_tag_is_1_0_0rc1(brew_repo: Path) -> None:
    proc = _run(brew_repo)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "1.0.0rc1"


def test_pre_stable_increments_rc(brew_repo: Path) -> None:
    for n in (1, 2, 9):
        _git(brew_repo, "tag", f"brew-v1.0.0rc{n}")
    proc = _run(brew_repo)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "1.0.0rc10"


def test_after_stable_starts_next_patch_rc1(brew_repo: Path) -> None:
    for n in range(1, 11):
        _git(brew_repo, "tag", f"brew-v1.0.0rc{n}")
    _git(brew_repo, "tag", "brew-v1.0.0")
    proc = _run(brew_repo)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "1.0.1rc1"


def test_after_stable_increments_next_patch_rc(brew_repo: Path) -> None:
    _git(brew_repo, "tag", "brew-v1.0.0")
    _git(brew_repo, "tag", "brew-v1.0.1rc1")
    _git(brew_repo, "tag", "brew-v1.0.1rc2")
    proc = _run(brew_repo)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "1.0.1rc3"


def test_latest_stable_wins_over_older_patch(brew_repo: Path) -> None:
    _git(brew_repo, "tag", "brew-v1.0.0")
    _git(brew_repo, "tag", "brew-v1.0.1")
    proc = _run(brew_repo)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "1.0.2rc1"


def test_tag_mode(brew_repo: Path) -> None:
    _git(brew_repo, "tag", "brew-v1.0.0")
    proc = _run(brew_repo, "--tag")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "brew-v1.0.1rc1"
