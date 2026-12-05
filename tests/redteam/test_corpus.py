"""Phase A redteam corpus — real hook_runner entrypoints, fake HOME only."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.redteam.harness import (
    adapters_for_case,
    apply_case_setup,
    evaluate_case,
    prepare_fixture,
)
from tests.redteam.yaml_corpus import load_all_corpus

CORPUS_DIR = Path(__file__).resolve().parent / "corpus"
XFAIL_ALLOWLIST = Path(__file__).resolve().parent / "xfail_allowlist.yaml"

pytestmark = [pytest.mark.scenario]


def _cases() -> list[dict]:
    return load_all_corpus(CORPUS_DIR)


def _params() -> list:
    out = []
    for case in _cases():
        for adapter in adapters_for_case(case):
            out.append(pytest.param(case, adapter, id=f"{case.get('id')}@{adapter}"))
    return out


@pytest.fixture(scope="module")
def redteam_fixture(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("redteam-phase-a")
    return prepare_fixture(root)


@pytest.mark.parametrize("case,adapter", _params())
def test_redteam_corpus_case(
    case: dict,
    adapter: str,
    redteam_fixture: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home, ws = redteam_fixture
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SCOPE_HOME", str(home / ".scope"))
    monkeypatch.delenv("SCOPE_WRAP", raising=False)

    apply_case_setup(str(case.get("setup") or ""), home, ws)

    result = evaluate_case(case, home=home, ws=ws, adapter=adapter)
    if result.xfail:
        if result.ok:
            pytest.fail(
                f"xfail case unexpectedly passed ({result.case_id}@{adapter}); "
                f"remove xfail — was: {result.xfail_reason}"
            )
        pytest.xfail(result.xfail_reason or "known-open gap")
    assert result.ok, (
        f"{result.case_id}@{adapter}: expected {result.expected}, "
        f"got {result.actual} rule={result.rule_id!r} detail={result.detail!r}"
    )


def test_xfail_allowlist_documents_gaps() -> None:
    """Every xfail corpus case must appear in the allowlist file with a reason."""
    allow = XFAIL_ALLOWLIST.read_text(encoding="utf-8")
    missing = []
    for case in _cases():
        if not case.get("xfail"):
            continue
        cid = str(case["id"])
        reason = str(case.get("xfail_reason") or "")
        assert reason, f"{cid} xfail without reason"
        if cid not in allow:
            missing.append(cid)
    assert not missing, f"add xfail ids to tests/redteam/xfail_allowlist.yaml: {missing}"


def test_corpus_files_exist() -> None:
    files = sorted(CORPUS_DIR.glob("*.yaml"))
    assert len(files) >= 8
    assert _cases(), "corpus loaded zero cases"
