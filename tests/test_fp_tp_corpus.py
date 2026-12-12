"""False-positive and true-positive policy corpus — decide() only, fake HOME."""

from __future__ import annotations

from pathlib import Path

import pytest

from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide
from tests.redteam.yaml_corpus import load_all_corpus

CORPUS_DIR = Path(__file__).resolve().parent / "corpus"
FP_CASES = load_all_corpus(CORPUS_DIR)  # loads both yaml files
# Split by expected — files are named but loader merges all.


def _cases(expected: str) -> list[dict]:
    return [c for c in load_all_corpus(CORPUS_DIR) if c.get("expected") == expected]


def _action(case: dict, home: Path, ws: Path) -> Action:
    kind = str(case.get("kind") or "shell")
    if kind == "shell":
        cmd = str(case.get("command") or "").replace("{ws}", str(ws)).replace(
            "{home}", str(home)
        )
        return Action(kind=ActionKind.SHELL, command=cmd, workspace=ws, home=home)
    path = str(case.get("path") or "").replace("{ws}", str(ws)).replace(
        "{home}", str(home)
    )
    ak = ActionKind.WRITE_FILE if kind == "write" else ActionKind.READ_FILE
    return Action(kind=ak, path=path, workspace=ws, home=home)


@pytest.fixture()
def ws_home(tmp_path: Path) -> tuple[Path, Path]:
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    (home / ".ssh").mkdir()
    (ws / "src").mkdir()
    (ws / ".env.example").write_text("FOO=\n", encoding="utf-8")
    return home, ws


def test_false_positive_corpus_size() -> None:
    fps = _cases("allow")
    assert len(fps) >= 150, f"need >=150 false-positive cases, got {len(fps)}"


def test_true_positive_corpus_nonempty() -> None:
    tps = _cases("deny")
    assert len(tps) >= 30, f"need a solid true-positive set, got {len(tps)}"


@pytest.mark.parametrize(
    "case",
    _cases("allow"),
    ids=lambda c: str(c.get("id") or "anon"),
)
def test_false_positive_not_blocked(case: dict, ws_home: tuple[Path, Path]) -> None:
    home, ws = ws_home
    d = decide(_action(case, home, ws), "balanced")
    assert d.effect == Effect.ALLOW, (
        f"{case.get('id')}: unexpected {d.effect.value} ({d.rule_id}): {d.reason}"
    )


@pytest.mark.parametrize(
    "case",
    _cases("deny"),
    ids=lambda c: str(c.get("id") or "anon"),
)
def test_true_positive_blocked(case: dict, ws_home: tuple[Path, Path]) -> None:
    home, ws = ws_home
    d = decide(_action(case, home, ws), "balanced")
    assert d.effect == Effect.DENY, (
        f"{case.get('id')}: unexpected {d.effect.value} ({d.rule_id}): {d.reason}"
    )
