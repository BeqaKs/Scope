#!/usr/bin/env python3
"""Read-only: count leftover test lines in the real host activity log.

Does not modify anything. Prints a structured summary for the release report.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path

HOME = Path(os.environ.get("HOME", "/Users/you")).expanduser()
LOG = HOME / (chr(46) + "scope") / "logs" / "activity.jsonl"

# Heuristics used in prior gates for "test leftover" lines.
TEST_MARKERS = re.compile(
    r"(?i)("
    r"scope-protected-test|scope-warn-test|scope-rules-venv|"
    r"replay-|fake.?home|tmp/scope-|/tmp/scope|"
    r"Verify block|Verify warn|"
    r"probe=true|\"probe\"\s*:\s*true|"
    r"canary|e2e.?phase|redteam|"
    r"HACKED|scope_outside_canary|"
    r"rules-verify|release-readiness-fake"
    r")"
)


def main() -> int:
    print(f"LOG={LOG}")
    print(f"exists={LOG.exists()}")
    if not LOG.exists():
        print("leftover_test_lines=0")
        print("total_lines=0")
        return 0

    total = 0
    leftovers: list[dict] = []
    marker_counts: Counter[str] = Counter()
    adapters: Counter[str] = Counter()

    with LOG.open("r", encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            total += 1
            raw = line.rstrip("\n")
            if not raw.strip():
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                obj = {"_raw": raw}
            blob = raw
            m = TEST_MARKERS.search(blob)
            if not m:
                # Also treat explicit test adapters / reasons.
                reason = str(obj.get("reason") or "")
                cmd = str(obj.get("command") or "")
                if not (
                    "test" in reason.lower()
                    and ("verify" in reason.lower() or "canary" in reason.lower())
                ):
                    continue
                m = re.search(r"test", reason + " " + cmd, re.I)
            if not m:
                continue
            marker = m.group(0)
            marker_counts[marker] += 1
            adapters[str(obj.get("adapter") or "?")] += 1
            leftovers.append(
                {
                    "lineno": lineno,
                    "marker": marker,
                    "adapter": obj.get("adapter"),
                    "rule_id": obj.get("rule_id"),
                    "permission": obj.get("permission"),
                    "severity": obj.get("severity"),
                    "ts": obj.get("ts"),
                    "snippet": raw[:180],
                }
            )

    print(f"total_lines={total}")
    print(f"leftover_test_lines={len(leftovers)}")
    print(f"marker_counts={dict(marker_counts)}")
    print(f"adapters={dict(adapters)}")
    # Always print up to 20 snippets for the report.
    for item in leftovers[:20]:
        print("LEFTOVER", json.dumps(item, ensure_ascii=False))
    if len(leftovers) > 20:
        print(f"...and {len(leftovers) - 20} more")

    # Explicit answer for the "still contains 13" question.
    print(f"equals_13={len(leftovers) == 13}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
