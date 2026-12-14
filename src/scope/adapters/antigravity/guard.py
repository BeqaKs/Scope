"""Antigravity CLI PreToolUse — same policy engine; ``decision: deny`` on exit 0.

Docs (antigravity.google/docs/hooks): camelCase stdin (``toolCall`` /
``CommandLine`` / ``Path``); deny requires exit 0 + JSON. Allow is empty
stdout. User hooks fail open on crash/timeout — this process must never
non-zero-exit on a policy deny.
"""

from __future__ import annotations

import sys
from typing import Any

from scope.adapters.pretool_guard import evaluate_logged, run_guard

ADAPTER = "antigravity"


def evaluate(raw: dict[str, Any]) -> dict[str, Any]:
    return evaluate_logged(raw, adapter=ADAPTER)


def main() -> int:
    return run_guard(ADAPTER, evaluate)


if __name__ == "__main__":
    sys.exit(main())
