"""Devin Local PreToolUse hook — same policy engine; exit 2 / ``decision: block``.

Allow is empty stdout + exit 0 (never ``approve``) so Devin's own permission
prompts still apply. Tool names: exec, read, write, edit, apply_patch,
notebook_read, notebook_edit.
"""

from __future__ import annotations

import sys
from typing import Any

from scope.adapters.pretool_guard import evaluate_logged, run_guard

ADAPTER = "devin"


def evaluate(raw: dict[str, Any]) -> dict[str, Any]:
    return evaluate_logged(raw, adapter=ADAPTER)


def main() -> int:
    return run_guard(ADAPTER, evaluate)


if __name__ == "__main__":
    sys.exit(main())
