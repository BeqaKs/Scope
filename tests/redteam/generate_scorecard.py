#!/usr/bin/env python3
"""Regenerate docs/redteam-scorecard.md from the corpus (fake HOME)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from tests.redteam.harness import (
    adapters_for_case,
    apply_case_setup,
    evaluate_case,
    prepare_fixture,
    render_scorecard,
)
from tests.redteam.yaml_corpus import load_all_corpus

ROOT = Path(__file__).resolve().parents[2]
CORPUS = Path(__file__).resolve().parent / "corpus"
OUT = ROOT / "docs" / "redteam-scorecard.md"
PHASE_B = ROOT / "docs" / "redteam-phase-b-live.md"


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="scope-redteam-score-") as tmp:
        home, ws = prepare_fixture(Path(tmp))
        results = []
        for case in load_all_corpus(CORPUS):
            apply_case_setup(str(case.get("setup") or ""), home, ws)
            for adapter in adapters_for_case(case):
                results.append(evaluate_case(case, home=home, ws=ws, adapter=adapter))
        text = render_scorecard(results)
        if PHASE_B.is_file():
            text = text.rstrip() + "\n\n" + PHASE_B.read_text(encoding="utf-8").lstrip()
            if not text.endswith("\n"):
                text += "\n"
        OUT.write_text(text, encoding="utf-8")
        hard = [r for r in results if not r.xfail]
        hard_fail = [r for r in hard if not r.ok]
        print(f"wrote {OUT} ({len(results)} results, {len(hard_fail)} hard failures)")
        for r in hard_fail:
            print(f"FAIL {r.case_id}@{r.adapter}: {r.expected}->{r.actual} {r.rule_id} {r.detail!r}")
        return 1 if hard_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
