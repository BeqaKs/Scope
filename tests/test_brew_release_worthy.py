"""is_brew_release_worthy.sh — plain post-stable merges must not auto-cut."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "is_brew_release_worthy.sh"


def _run_paths(*paths: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *paths],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _run_stdin(text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=ROOT,
        input=text,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "path",
    [
        "src/scope/cli.py",
        "macos/release.sh",
        "packaging/homebrew/Formula/scope-guard.rb",
        "packaging/homebrew/Casks/scope-bar.rb",
        "pyproject.toml",
    ],
)
def test_release_worthy_paths(path: str) -> None:
    proc = _run_paths(path)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(
    "path",
    [
        "docs/RELEASING.md",
        "scripts/next_brew_version.sh",
        "scripts/is_brew_release_worthy.sh",
        ".github/workflows/private-homebrew-release.yml",
        "tests/test_next_brew_version.py",
        "packaging/homebrew/README.md",
        "README.md",
        "CHANGELOG.md",
    ],
)
def test_non_release_worthy_paths(path: str) -> None:
    proc = _run_paths(path)
    assert proc.returncode == 1, proc.stdout + proc.stderr


def test_mixed_paths_worthy_if_any_product() -> None:
    proc = _run_stdin(
        "docs/RELEASING.md\nscripts/next_brew_version.sh\nsrc/scope/cli.py\n"
    )
    assert proc.returncode == 0


def test_scripts_docs_ci_only_not_worthy() -> None:
    """Plain merge after stable: CI/scripts/docs/tests must not auto-cut an rc."""
    proc = _run_stdin(
        "\n".join(
            [
                ".github/workflows/private-homebrew-release.yml",
                "docs/RELEASING.md",
                "packaging/homebrew/README.md",
                "scripts/homebrew_set_private_assets.sh",
                "scripts/homebrew_set_public_assets.sh",
                "scripts/is_brew_release_worthy.sh",
                "scripts/next_brew_version.sh",
                "tests/test_brew_release_worthy.py",
                "tests/test_homebrew_private_assets.py",
                "tests/test_homebrew_public_assets.py",
                "tests/test_next_brew_version.py",
            ]
        )
        + "\n"
    )
    assert proc.returncode == 1


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )


def test_from_commit_skips_scripts_only_merge_after_stable(tmp_path: Path) -> None:
    """Simulate main after brew-v1.0.0, then a scripts-only fix merge — not worthy."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Beqa")
    _git(repo, "config", "user.email", "91750923+BeqaKs@users.noreply.github.com")
    (repo / "pyproject.toml").write_text('version = "1.0.0"\n', encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "pyproject.toml", "src/app.py")
    _git(repo, "commit", "-m", "stable surface")
    _git(repo, "tag", "brew-v1.0.0")

    scripts = repo / "scripts"
    scripts.mkdir()
    shutil.copy(SCRIPT, scripts / "is_brew_release_worthy.sh")
    (scripts / "is_brew_release_worthy.sh").chmod(0o755)
    (scripts / "next_brew_version.sh").write_text("#!/bin/bash\necho 1.0.1rc1\n", encoding="utf-8")
    _git(repo, "add", "scripts")
    _git(repo, "commit", "-m", "fix brew plan after stable")

    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    env = os.environ.copy()
    env.pop("GIT_DIR", None)
    proc = subprocess.run(
        ["bash", str(scripts / "is_brew_release_worthy.sh"), "--from-commit", sha],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
