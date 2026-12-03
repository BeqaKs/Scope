"""Cline PreToolUse hook — same policy engine; ``cancel`` / ``errorMessage`` wire.

Input is either the CLI shape (``tool_call.name`` + ``tool_call.input``) or the
extension shape (``preToolUse.toolName`` + stringified ``preToolUse.parameters``).
Tools: run_commands, read_files, editor, apply_patch. Allow is ``{"cancel": false}``.
"""

from __future__ import annotations

import sys
from typing import Any

from scope.adapters.pretool_guard import evaluate_logged, run_guard

ADAPTER = "cline"


def evaluate(raw: dict[str, Any]) -> dict[str, Any]:
    return evaluate_logged(raw, adapter=ADAPTER)


def main() -> int:
    return run_guard(ADAPTER, evaluate)


if __name__ == "__main__":
    sys.exit(main())
