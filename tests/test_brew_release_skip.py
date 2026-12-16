"""Subject-only skip for private Homebrew bot follow-up commits.

The publish step writes: ``chore: brew <version> [brew-release]``.
Human merges that mention ``[brew-release]`` in the body must not skip.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "is_brew_release_commit.sh"

# Merge of PR #67 — body contains [brew-release]; must NOT skip.
MERGE_422E0B5 = "422e0b5d80b05bb733bdbb718ecb8ae3a685475f"
# Real bot bump on main — must skip.
BOT_RC7 = "1f50e5946033ea1cfd961e60c3d2d4d22791c758"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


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


def test_merge_422e0b5_must_not_skip() -> None:
    """Regression: PR #67 merge body mentions [brew-release] but is not a bump."""
    subject = subprocess.run(
        ["git", "log", "-1", "--pretty=%s", MERGE_422E0B5],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    body = subprocess.run(
        ["git", "log", "-1", "--pretty=%b", MERGE_422E0B5],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "[brew-release]" in body
    assert "chore: brew" not in subject

    proc = _run(MERGE_422E0B5)
    assert proc.returncode == 1, proc.stderr


def test_bot_rc7_bump_must_skip() -> None:
    subject = subprocess.run(
        ["git", "log", "-1", "--pretty=%s", BOT_RC7],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert subject == "chore: brew 1.0.0rc7 [brew-release]"

    proc = _run(BOT_RC7)
    assert proc.returncode == 0, proc.stderr
