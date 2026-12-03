"""Gemini CLI BeforeTool hook — same policy engine; ``decision: deny`` on exit 0.

Docs prefer JSON on exit 0; stdout must carry nothing but the final JSON, so
the reason also goes to stderr. Allow is empty stdout + exit 0. Tools:
run_shell_command, read_file, read_many_files, write_file, replace, list_directory.
"""

from __future__ import annotations

import sys
from typing import Any

from scope.adapters.pretool_guard import evaluate_logged, run_guard

ADAPTER = "gemini_cli"


def evaluate(raw: dict[str, Any]) -> dict[str, Any]:
    return evaluate_logged(raw, adapter=ADAPTER)


def main() -> int:
    return run_guard(ADAPTER, evaluate)


if __name__ == "__main__":
    sys.exit(main())
