"""Resilient hook entrypoint — timeouts, crashes, missing config (D053).

Agents invoke ``python -m scope.adapters.hook_runner`` via the shell launcher.
Exit codes are only 0 (allow) or 2 (deny). Never hangs past SCOPE_HOOK_TIMEOUT.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import traceback
from typing import Any

DEFAULT_TIMEOUT_SEC = 8
_MAX_STDIN_BYTES = 1_000_000

# Cursor-shaped allow (also accepted for PreToolUse-style agents that ignore it).
_ALLOW_CURSOR = {
    "permission": "allow",
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
    },
}


def _timeout_sec() -> int:
    raw = os.environ.get("SCOPE_HOOK_TIMEOUT", "").strip()
    if not raw:
        return DEFAULT_TIMEOUT_SEC
    try:
        return max(1, min(120, int(raw)))
    except ValueError:
        return DEFAULT_TIMEOUT_SEC


def _adapter_id() -> str:
    return (os.environ.get("SCOPE_ADAPTER") or "cursor").strip().lower()


def _guard_module_for(adapter: str) -> str:
    if adapter in {"claude", "claude_code", "claude-code"}:
        return "scope.adapters.claude_code.guard"
    if adapter == "codex":
        return "scope.adapters.codex.guard"
    return "scope.adapters.cursor.guard"


def _emit_allow(message: str) -> int:
    print(message, file=sys.stderr)
    adapter = _adapter_id()
    if adapter in {"claude", "claude_code", "claude-code", "codex"}:
        # Claude/Codex allow = empty stdout + exit 0 (D031).
        return 0
    json.dump(_ALLOW_CURSOR, sys.stdout)
    sys.stdout.write("\n")
    return 0


def _emit_deny(user_message: str, *, rule_id: str, reason: str) -> int:
    print(user_message, file=sys.stderr)
    adapter = _adapter_id()
    result = {
        "permission": "deny",
        "user_message": user_message,
        "agent_message": user_message,
        "rule_id": rule_id,
        "reason": reason,
    }
    if adapter in {"claude", "claude_code", "claude-code", "codex"}:
        from scope.adapters.hook_wire import claude_or_codex_wire

        text, code = claude_or_codex_wire(result)
        if text:
            sys.stdout.write(text)
        return code
    payload = {
        "permission": "deny",
        "user_message": user_message,
        "agent_message": user_message,
    }
    json.dump(payload, sys.stdout)
    sys.stdout.write("\n")
    return 2


def _scope_home_missing() -> bool:
    home = os.environ.get("SCOPE_HOME", "").strip()
    if home:
        return not os.path.isdir(home)
    # Default ~/.scope via HOME
    home_env = os.environ.get("HOME", "").strip()
    if not home_env:
        return False
    return not os.path.isdir(os.path.join(home_env, ".scope"))


class _Timeout(Exception):
    pass


def _alarm_handler(signum: int, frame: Any) -> None:  # noqa: ARG001
    raise _Timeout("guard timed out")


def _run_guard(module_name: str) -> int:
    import importlib

    mod = importlib.import_module(module_name)
    main = getattr(mod, "main", None)
    if not callable(main):
        return _emit_deny(
            "Scope: guard crashed — blocked for safety. Fix: scope doctor",
            rule_id="hook.fail_closed",
            reason="guard module has no main()",
        )
    return int(main())


def main(argv: list[str] | None = None) -> int:
    _ = argv  # reserved for future --module override
    if _scope_home_missing():
        return _emit_allow(
            "Scope home missing — allowing this turn. Fix: scope init"
        )

    # Soft-warn on missing/corrupt state; guards already default to balanced.
    try:
        from scope.config.paths import scope_paths
        from scope.config.state import load_state

        paths = scope_paths()
        if paths.scope_home.is_dir() and load_state(paths) is None and paths.state_file.is_file():
            print(
                "Scope: config corrupt; using balanced defaults. Fix: scope init",
                file=sys.stderr,
            )
        elif paths.scope_home.is_dir() and load_state(paths) is None:
            print(
                "Scope: config missing; using balanced defaults. Fix: scope init",
                file=sys.stderr,
            )
    except Exception:  # noqa: BLE001
        print(
            "Scope: config missing or corrupt; using balanced defaults. Fix: scope init",
            file=sys.stderr,
        )

    adapter = _adapter_id()
    module_name = _guard_module_for(adapter)
    timeout = _timeout_sec()

    if hasattr(signal, "SIGALRM"):
        old = signal.signal(signal.SIGALRM, _alarm_handler)
        signal.alarm(timeout)
        try:
            return _run_guard(module_name)
        except _Timeout:
            return _emit_deny(
                "Scope: guard timed out — blocked. Fix: scope doctor",
                rule_id="hook.timeout",
                reason=f"guard exceeded {timeout}s",
            )
        except Exception as exc:  # noqa: BLE001
            try:
                print(traceback.format_exc(), file=sys.stderr)
            except OSError:
                pass
            return _emit_deny(
                f"Scope: guard crashed — blocked for safety ({type(exc).__name__}). Fix: scope doctor",
                rule_id="hook.fail_closed",
                reason=f"hook runner crash ({type(exc).__name__})",
            )
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)

    # Platforms without SIGALRM: still catch crashes; timeout is best-effort.
    try:
        return _run_guard(module_name)
    except Exception as exc:  # noqa: BLE001
        try:
            print(traceback.format_exc(), file=sys.stderr)
        except OSError:
            pass
        return _emit_deny(
            f"Scope: guard crashed — blocked for safety ({type(exc).__name__}). Fix: scope doctor",
            rule_id="hook.fail_closed",
            reason=f"hook runner crash ({type(exc).__name__})",
        )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
