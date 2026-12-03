"""Minimal MCP stdio proxy — policy gate on tools/call (prototype)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from scope.core.models import Action, ActionKind, Effect
from scope.core.policy import decide


def proxy_enabled() -> bool:
    return os.environ.get("SCOPE_MCP_PROXY", "").strip() in {"1", "true", "yes"}


def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home()).expanduser()


def _decide_tool_call(name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
    """Map a subset of MCP tools onto Scope Actions."""
    home = _home()
    ws = Path(os.environ.get("SCOPE_WORKSPACE") or Path.cwd())
    lower = name.lower()
    if "shell" in lower or "bash" in lower or "exec" in lower:
        cmd = str(arguments.get("command") or arguments.get("cmd") or "")
        d = decide(
            Action(kind=ActionKind.SHELL, command=cmd, workspace=ws, home=home),
            os.environ.get("SCOPE_PROFILE") or "balanced",
        )
        return d.effect == Effect.ALLOW, d.reason
    path = (
        arguments.get("path")
        or arguments.get("file_path")
        or arguments.get("filePath")
        or arguments.get("uri")
    )
    if path and ("read" in lower or "get" in lower or "fetch" in lower):
        d = decide(
            Action(kind=ActionKind.READ_FILE, path=str(path), workspace=ws, home=home),
            os.environ.get("SCOPE_PROFILE") or "balanced",
        )
        return d.effect == Effect.ALLOW, d.reason
    if path and ("write" in lower or "edit" in lower or "create" in lower):
        d = decide(
            Action(kind=ActionKind.WRITE_FILE, path=str(path), workspace=ws, home=home),
            os.environ.get("SCOPE_PROFILE") or "balanced",
        )
        return d.effect == Effect.ALLOW, d.reason
    # Unknown tools: allow in prototype (do not claim full MCP coverage).
    return True, "prototype passthrough"


def _rpc_error(req_id: Any, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32000, "message": f"Scope MCP proxy denied: {message}"},
    }


def filter_request(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Return an error response to emit, or None to forward the request."""
    if msg.get("method") != "tools/call":
        return None
    params = msg.get("params") or {}
    name = str(params.get("name") or "")
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        arguments = {}
    ok, reason = _decide_tool_call(name, arguments)
    if ok:
        return None
    return _rpc_error(msg.get("id"), reason)


def relay(upstream_argv: list[str]) -> int:
    """Bidirectional stdio relay with policy on client→server tools/call."""
    if not upstream_argv:
        print("scope mcp-proxy: pass upstream MCP server argv after --", file=sys.stderr)
        return 2
    proc = subprocess.Popen(
        upstream_argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=sys.stderr,
        text=True,
        bufsize=1,
    )
    assert proc.stdin and proc.stdout
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                proc.stdin.write(line + "\n")
                proc.stdin.flush()
                continue
            if isinstance(msg, dict):
                err = filter_request(msg)
                if err is not None:
                    sys.stdout.write(json.dumps(err) + "\n")
                    sys.stdout.flush()
                    continue
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
            # One-response-per-request prototype (not a full MCP framing mux).
            out = proc.stdout.readline()
            if not out:
                break
            sys.stdout.write(out)
            sys.stdout.flush()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not proxy_enabled():
        print(
            "Scope MCP proxy prototype is off. Set SCOPE_MCP_PROXY=1 to enable "
            "(see docs/design/MCP_AND_AGENT_RUN.md).",
            file=sys.stderr,
        )
        return 2
    if "--" in argv:
        idx = argv.index("--")
        upstream = argv[idx + 1 :]
    else:
        upstream = argv
    return relay(upstream)
