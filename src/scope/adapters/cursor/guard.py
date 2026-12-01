"""Cursor permission hook — calls the deterministic policy engine (fail closed).

No LLM. Does not emit permission=ask (D015) until Cursor ask is verified.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

# Ensure installed package or src layout is importable when Cursor spawns the hook.
_HERE = Path(__file__).resolve()
for candidate in (_HERE.parents[3], _HERE.parents[2]):
    # .../src or site-packages parent
    if (candidate / "scope").is_dir() or (candidate / "scope" / "__init__.py").is_file():
        sys.path.insert(0, str(candidate))
        break


def _load_context() -> tuple[Any, Path, Path]:
    from scope.config.paths import scope_paths
    from scope.config.profiles import get_profile
    from scope.config.state import load_state

    paths = scope_paths()
    state = load_state(paths)
    profile_name = os.environ.get("SCOPE_PROFILE") or (state.profile.value if state else "balanced")
    profile = get_profile(profile_name)
    home = paths.home
    workspace = Path(os.environ.get("SCOPE_WORKSPACE") or os.environ.get("CURSOR_PROJECT_DIR") or Path.cwd())
    return profile, home, workspace


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    from scope.core.models import Action, ActionKind
    from scope.core.policy import decide

    profile, home, workspace = _load_context()
    command = str(payload.get("command") or "")
    file_path = str(payload.get("file_path") or payload.get("path") or "")

    if file_path and not command:
        kind = ActionKind.READ_FILE
    elif command and ("file_path" in payload or "path" in payload):
        # Shell that mentions a path — treat as shell (markers still caught).
        kind = ActionKind.SHELL
    elif command:
        kind = ActionKind.SHELL
    else:
        kind = ActionKind.OTHER

    action = Action(
        kind=kind,
        command=command or None,
        path=file_path or None,
        workspace=workspace,
        home=home,
    )
    decision = decide(action, profile)
    return decision.as_hook_response()


def main() -> int:
    """Fail closed: on unexpected errors, deny."""
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        result = evaluate(payload)
    except Exception as exc:  # noqa: BLE001 — fail closed for enforcement
        result = {
            "permission": "deny",
            "user_message": f"Scope: hook failed closed ({type(exc).__name__})",
            "agent_message": "Scope policy hook error; denying for safety.",
        }
        try:
            print(traceback.format_exc(), file=sys.stderr)
        except OSError:
            pass
    try:
        json.dump(result, sys.stdout)
        sys.stdout.write("\n")
    except OSError:
        return 2
    return 2 if result.get("permission") == "deny" else 0


if __name__ == "__main__":
    raise SystemExit(main())
