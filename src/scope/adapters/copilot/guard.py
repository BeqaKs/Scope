"""GitHub Copilot preToolUse hook — same policy engine; deny wire + exit 2.

Accepts the camelCase payload (``toolName`` / ``toolArgs`` as a JSON string) and
the PascalCase ``PreToolUse`` payload (``tool_name`` / ``tool_input``). Allow is
empty stdout + exit 0 so Copilot's own permission flow still runs.
"""

from __future__ import annotations

import sys
from typing import Any

from scope.adapters.pretool_guard import evaluate_logged, run_guard

ADAPTER = "copilot"


def evaluate(raw: dict[str, Any]) -> dict[str, Any]:
    return evaluate_logged(raw, adapter=ADAPTER)


def main() -> int:
    return run_guard(ADAPTER, evaluate)


if __name__ == "__main__":
    sys.exit(main())
