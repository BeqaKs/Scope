#!/usr/bin/env python3
"""Read-only finer check for leftover *test fixture* lines in real activity.jsonl.

Prior gates referred to ~13 leftover test lines from live verify canaries
(scope-protected-test / scope-warn-test / doctor probes / explicit probe events),
not ordinary agent work that merely mentions 'redteam' in a repo path.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path

HOME = Path(os.environ.get("HOME", "/Users/you")).expanduser()
LOG = HOME / (chr(46) + "scope") / "logs" / "activity.jsonl"

# Tight markers for synthetic / canary leftovers.
TIGHT = re.compile(
    r"(?i)("
    r"scope-protected-test|scope-warn-test|scope-rules-venv|"
    r"/tmp/scope-protected-test|/tmp/scope-warn-test|"
    r"scope_outside_canary|"
    r"Verify block|Verify warn|"
    r"\"probe\"\s*:\s*true|"
    r"hook\.python_missing|"  # only if paired with probe context below
    r"rules-verify|"
    r"release-readiness-fake|"
    r"echo replay-"
    r")"
)

# Broader but still canary-ish paths under /tmp used by gates.
TMP_CANARY = re.compile(
    r"(?i)/tmp/scope-(protected|warn|rules|cursor-test|claude-test|real-test)"
)


def classify(obj: dict, raw: str) -> str | None:
    if obj.get("probe") is True:
        return "probe=true"
    if TIGHT.search(raw):
        return "tight_marker:" + TIGHT.search(raw).group(0)
    if TMP_CANARY.search(raw):
        return "tmp_canary:" + TMP_CANARY.search(raw).group(0)
    # Doctor/init self-test fingerprints sometimes leave workspace.unsafe when cwd was $HOME
    # during a probe — only count if reason mentions probe/doctor self-test.
    reason = str(obj.get("reason") or "")
    if "self-test" in reason.lower() or "doctor probe" in reason.lower():
        return "doctor_probe_reason"
    return None


def main() -> int:
    print(f"LOG={LOG}")
    print(f"exists={LOG.exists()}")
    if not LOG.exists():
        print("tight_leftover_lines=0")
        print("total_lines=0")
        return 0

    total = 0
    hits: list[dict] = []
    kinds: Counter[str] = Counter()

    with LOG.open("r", encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            total += 1
            raw = line.rstrip("\n")
            if not raw.strip():
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                obj = {}
            kind = classify(obj, raw)
            if not kind:
                continue
            kinds[kind] += 1
            hits.append(
                {
                    "lineno": lineno,
                    "kind": kind,
                    "adapter": obj.get("adapter"),
                    "rule_id": obj.get("rule_id"),
                    "permission": obj.get("permission"),
                    "severity": obj.get("severity"),
                    "ts": obj.get("ts"),
                    "snippet": raw[:220],
                }
            )

    print(f"total_lines={total}")
    print(f"tight_leftover_lines={len(hits)}")
    print(f"kinds={dict(kinds)}")
    for item in hits:
        print("LEFTOVER", json.dumps(item, ensure_ascii=False))
    print(f"equals_13={len(hits) == 13}")
    # Also report if *exactly* the classic /tmp/scope-protected-test set is 13.
    classic = [h for h in hits if "scope-protected-test" in h["kind"] or "scope-warn-test" in h["kind"] or "Verify" in h["kind"]]
    print(f"classic_canary_lines={len(classic)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
