"""Subject-only skip for private Homebrew bot follow-up commits.

The publish step writes: ``chore: brew <version> [brew-release]``.
Human merges that mention ``[brew-release]`` in the body must not skip.

SHA-based checks use a throwaway git repo so shallow CI checkouts still pass.
Messages mirror real main commits ``422e0b5`` (PR #67 merge) and ``1f50e59``
(bot rc7 bump).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "is_brew_release_commit.sh"

# Exact subject/body from merge 422e0b5 (PR #67) — body has [brew-release].
MERGE_422E0B5_SUBJECT = (
    "Merge pull request #67 from BeqaKs/cursor/brew-release-skip-1622"
)
MERGE_422E0B5_BODY = (
    "fix(ci): skip Homebrew when workflow HEAD is [brew-release]"
)

# Exact subject from bot bump 1f50e59.
BOT_RC7_SUBJECT = "chore: brew 1.0.0rc7 [brew-release]"


def _run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        cwd=cwd or ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


@pytest.fixture
def commit_repo(tmp_path: Path) -> Path:
    """Minimal git repo for SHA-based script checks (no reliance on clone depth)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Beqa")
    _git(repo, "config", "user.email", "91750923+BeqaKs@users.noreply.github.com")
    (repo / "README").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "README")
    _git(repo, "commit", "-m", "seed")
    # Script lives under ROOT; copy it so ensure_commit/fetch paths stay local.
    scripts = repo / "scripts"
    scripts.mkdir()
    (scripts / "is_brew_release_commit.sh").write_text(
        SCRIPT.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return repo


@pytest.mark.parametrize(
    ("subject", "should_skip"),
    [
        ("chore: brew 1.0.0rc7 [brew-release]", True),
        ("chore: brew 1.0.0rc8 [brew-release]", True),
        ("chore: brew 2.0.0 [brew-release]", True),
        ("fix(ci): skip Homebrew when workflow HEAD is [brew-release]", False),
        (
            "Merge pull request #67 from BeqaKs/cursor/brew-release-skip-1622",
            False,
        ),
        ("chore: brew 1.0.0rc7 [brew-release] and more", False),
        ("prefix chore: brew 1.0.0rc7 [brew-release]", False),
        ("chore: brew 1.0.0rc7 [brew-release]\n\nextra body", False),
        ("[brew-release]", False),
        ("", False),
    ],
)
def test_brew_release_subject_matcher(subject: str, should_skip: bool) -> None:
    proc = _run("--subject", subject)
    assert proc.returncode in (0, 1), proc.stderr
    assert (proc.returncode == 0) is should_skip, (
        f"subject={subject!r} returncode={proc.returncode} stderr={proc.stderr!r}"
    )


def test_merge_422e0b5_message_must_not_skip() -> None:
    """Regression: PR #67 merge body mentions [brew-release] but is not a bump."""
    assert "[brew-release]" in MERGE_422E0B5_BODY
    assert "chore: brew" not in MERGE_422E0B5_SUBJECT
    proc = _run("--subject", MERGE_422E0B5_SUBJECT)
    assert proc.returncode == 1, proc.stderr


def test_bot_rc7_bump_subject_must_skip() -> None:
    assert BOT_RC7_SUBJECT == "chore: brew 1.0.0rc7 [brew-release]"
    proc = _run("--subject", BOT_RC7_SUBJECT)
    assert proc.returncode == 0, proc.stderr


def _run_repo(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Invoke the script copy under *repo* so ROOT/git resolve there."""
    script = repo / "scripts" / "is_brew_release_commit.sh"
    return subprocess.run(
        ["bash", str(script), *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def test_script_on_sha_merge_body_does_not_skip(commit_repo: Path) -> None:
    msg = f"{MERGE_422E0B5_SUBJECT}\n\n{MERGE_422E0B5_BODY}\n"
    _git(commit_repo, "commit", "--allow-empty", "-m", msg)
    sha = _git(commit_repo, "rev-parse", "HEAD")
    proc = _run_repo(commit_repo, sha)
    assert proc.returncode == 1, proc.stderr


def test_script_on_sha_bot_bump_skips(commit_repo: Path) -> None:
    _git(commit_repo, "commit", "--allow-empty", "-m", BOT_RC7_SUBJECT)
    sha = _git(commit_repo, "rev-parse", "HEAD")
    proc = _run_repo(commit_repo, sha)
    assert proc.returncode == 0, proc.stderr
