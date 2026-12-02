"""CLI version flags — package metadata is the single source of truth."""

from __future__ import annotations

import tomllib
from importlib.metadata import version as dist_version
from pathlib import Path

from typer.testing import CliRunner

from scope import __version__
from scope.cli.main import app

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[1]


def test_version_from_package_metadata() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    expected = pyproject["project"]["version"]
    assert expected == "1.0.0rc1"
    assert dist_version("scope-guard") == expected
    assert __version__ == expected


def test_version_command_and_flags_match() -> None:
    expected = __version__
    for args in (["version"], ["--version"], ["-V"]):
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.stdout + (result.stderr or "")
        assert result.stdout.strip() == expected
