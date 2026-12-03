"""Kiro PreToolUse hook — same policy engine; non-zero exit blocks.

Deny is exit 2 with the reason on stderr; stdout stays empty because Kiro adds
stdout to the agent's context on exit 0. Allow is empty stdout + exit 0.
"""

from __future__ import annotations

import sys
from typing import Any

from scope.adapters.pretool_guard import evaluate_logged, run_guard

ADAPTER = "kiro"


def evaluate(raw: dict[str, Any]) -> dict[str, Any]:
    return evaluate_logged(raw, adapter=ADAPTER)


def main() -> int:
    return run_guard(ADAPTER, evaluate)


if __name__ == "__main__":
    sys.exit(main())
