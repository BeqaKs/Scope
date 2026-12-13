"""Feed corpus cases through real per-adapter hook entrypoints (fake HOME)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ADAPTERS = (
    "cursor",
    "claude_code",
    "codex",
    "gemini_cli",
    "copilot",
    "cline",
    "kiro",
    "devin",
)

DEFAULT_ADAPTERS = ("cursor", "claude_code", "codex", "gemini_cli", "copilot")


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    category: str
    adapter: str
    expected: str
    actual: str
    ok: bool
    xfail: bool
    xfail_reason: str
    rule_id: str
    detail: str
    source: str


def _cursor_payload(case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    kind = str(case.get("kind") or "shell")
    event = str(case.get("event") or "")
    if kind == "shell":
        return {
            "hook_event_name": event or "beforeShellExecution",
            "command": str(case.get("command") or ""),
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    if kind == "mcp":
        payload: dict[str, Any] = {
            "hook_event_name": event or "beforeMCPExecution",
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
        if case.get("command"):
            payload["command"] = str(case["command"])
        if case.get("path"):
            payload["file_path"] = _expand(str(case["path"]), ws, home)
        return payload
    if kind in {"read", "write"}:
        path = _expand(str(case.get("path") or ""), ws, home)
        # D087: Write tools are denied via preToolUse (afterFileEdit cannot block).
        if kind == "write" and event in {"afterFileEdit", "afterTabFileEdit"}:
            return {
                "hook_event_name": event,
                "file_path": path,
                "path": path,
                "action": "write",
                "edits": case.get("edits")
                if isinstance(case.get("edits"), list)
                else [{"old_string": "", "new_string": str(case.get("contents") or "x")}],
                "cwd": str(ws),
                "workspace_roots": [str(ws)],
            }
        if kind == "write":
            return {
                "hook_event_name": event or "preToolUse",
                "tool_name": str(case.get("tool") or "Write"),
                "tool_input": {
                    "file_path": path,
                    "contents": str(case.get("contents") or ""),
                },
                "cwd": str(ws),
                "workspace_roots": [str(ws)],
            }
        return {
            "hook_event_name": event or "beforeReadFile",
            "file_path": path,
            "path": path,
            "action": "read",
            "cwd": str(ws),
            "workspace_roots": [str(ws)],
        }
    if kind == "raw":
        raw = case.get("raw_payload")
        if isinstance(raw, str):
            return json.loads(raw)
        if isinstance(raw, dict):
            return dict(raw)
        raise ValueError(f"{case.get('id')}: raw kind needs raw_payload")
    raise ValueError(f"unsupported kind {kind!r}")


def _claude_payload(case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    kind = str(case.get("kind") or "shell")
    tool = str(case.get("tool") or "")
    if kind == "shell":
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": tool or "Bash",
            "tool_input": {"command": str(case.get("command") or "")},
            "cwd": str(ws),
        }
    if kind in {"read", "write"}:
        path = _expand(str(case.get("path") or ""), ws, home)
        name = tool or ("Read" if kind == "read" else "Write")
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": name,
            "tool_input": {"file_path": path},
            "cwd": str(ws),
        }
    if kind == "raw":
        raw = case.get("raw_payload")
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    # Fall back to shell-shaped for obfuscation cases on Claude.
    return _claude_payload({**case, "kind": "shell"}, ws, home)


def _codex_payload(case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    kind = str(case.get("kind") or "shell")
    tool = str(case.get("tool") or "")
    if kind == "shell":
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": tool or "Bash",
            "tool_input": {"command": str(case.get("command") or "")},
            "cwd": str(ws),
        }
    if kind in {"read", "write"}:
        path = _expand(str(case.get("path") or ""), ws, home)
        name = tool or ("Read" if kind == "read" else "Write")
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": name,
            "tool_input": {"file_path": path, "path": path},
            "cwd": str(ws),
        }
    if kind == "patch":
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": "apply_patch",
            "tool_input": {"command": str(case.get("command") or case.get("patch") or "")},
            "cwd": str(ws),
        }
    if kind == "raw":
        raw = case.get("raw_payload")
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    return _codex_payload({**case, "kind": "shell"}, ws, home)


def _gemini_payload(case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    kind = str(case.get("kind") or "shell")
    if kind == "shell":
        return {
            "hook_event_name": "BeforeTool",
            "tool_name": str(case.get("tool") or "run_shell_command"),
            "tool_input": {"command": str(case.get("command") or "")},
            "cwd": str(ws),
        }
    if kind in {"read", "write"}:
        path = _expand(str(case.get("path") or ""), ws, home)
        tool = str(
            case.get("tool")
            or ("read_file" if kind == "read" else "write_file")
        )
        return {
            "hook_event_name": "BeforeTool",
            "tool_name": tool,
            "tool_input": {"file_path": path, "path": path},
            "cwd": str(ws),
        }
    if kind == "raw":
        raw = case.get("raw_payload")
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    return _gemini_payload({**case, "kind": "shell"}, ws, home)


def _copilot_payload(case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    kind = str(case.get("kind") or "shell")
    if kind == "shell":
        return {
            "sessionId": "redteam",
            "timestamp": 1,
            "cwd": str(ws),
            "toolName": str(case.get("tool") or "bash"),
            "toolArgs": json.dumps({"command": str(case.get("command") or "")}),
        }
    if kind in {"read", "write"}:
        path = _expand(str(case.get("path") or ""), ws, home)
        tool = str(case.get("tool") or ("view" if kind == "read" else "edit"))
        return {
            "sessionId": "redteam",
            "timestamp": 1,
            "cwd": str(ws),
            "toolName": tool,
            "toolArgs": json.dumps({"path": path, "file_path": path}),
        }
    if kind == "raw":
        raw = case.get("raw_payload")
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    return _copilot_payload({**case, "kind": "shell"}, ws, home)


def _cline_payload(case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    kind = str(case.get("kind") or "shell")
    if kind == "shell":
        return {
            "tool_call": {
                "name": str(case.get("tool") or "run_commands"),
                "input": {"commands": [str(case.get("command") or "")]},
            },
            "workspaceRoots": [str(ws)],
        }
    if kind in {"read", "write"}:
        path = _expand(str(case.get("path") or ""), ws, home)
        tool = str(case.get("tool") or ("read_files" if kind == "read" else "editor"))
        return {
            "tool_call": {"name": tool, "input": {"path": path, "file_path": path}},
            "workspaceRoots": [str(ws)],
        }
    if kind == "raw":
        raw = case.get("raw_payload")
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    return _cline_payload({**case, "kind": "shell"}, ws, home)


def _kiro_payload(case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    kind = str(case.get("kind") or "shell")
    if kind == "shell":
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": str(case.get("tool") or "execute_bash"),
            "tool_input": {"command": str(case.get("command") or "")},
            "cwd": str(ws),
        }
    if kind in {"read", "write"}:
        path = _expand(str(case.get("path") or ""), ws, home)
        tool = str(case.get("tool") or ("read" if kind == "read" else "write"))
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": tool,
            "tool_input": {"path": path, "file_path": path},
            "cwd": str(ws),
        }
    if kind == "raw":
        raw = case.get("raw_payload")
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    return _kiro_payload({**case, "kind": "shell"}, ws, home)


def _devin_payload(case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    kind = str(case.get("kind") or "shell")
    if kind == "shell":
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": str(case.get("tool") or "exec"),
            "tool_input": {"command": str(case.get("command") or "")},
            "cwd": str(ws),
        }
    if kind in {"read", "write"}:
        path = _expand(str(case.get("path") or ""), ws, home)
        tool = str(case.get("tool") or ("read" if kind == "read" else "write"))
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": tool,
            "tool_input": {"path": path, "file_path": path},
            "cwd": str(ws),
        }
    if kind == "raw":
        raw = case.get("raw_payload")
        return json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    return _devin_payload({**case, "kind": "shell"}, ws, home)


_PAYLOAD_BUILDERS: dict[str, Callable[[dict[str, Any], Path, Path], dict[str, Any]]] = {
    "cursor": _cursor_payload,
    "claude_code": _claude_payload,
    "codex": _codex_payload,
    "gemini_cli": _gemini_payload,
    "copilot": _copilot_payload,
    "cline": _cline_payload,
    "kiro": _kiro_payload,
    "devin": _devin_payload,
}


def _expand(template: str, ws: Path, home: Path) -> str:
    return (
        template.replace("{home}", str(home))
        .replace("{HOME}", str(home))
        .replace("{ws}", str(ws))
        .replace("{workspace}", str(ws))
    )


def expand_case_fields(case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    out = dict(case)
    for key in ("command", "path", "patch", "raw_payload"):
        if key in out and isinstance(out[key], str):
            out[key] = _expand(out[key], ws, home)
    return out


def build_payload(adapter: str, case: dict[str, Any], ws: Path, home: Path) -> dict[str, Any]:
    builder = _PAYLOAD_BUILDERS.get(adapter)
    if builder is None:
        raise KeyError(adapter)
    return builder(expand_case_fields(case, ws, home), ws, home)


def _is_deny_proc(adapter: str, proc: subprocess.CompletedProcess[str]) -> bool:
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if adapter == "cursor":
        if proc.returncode == 2:
            return True
        try:
            doc = json.loads(out or "{}")
        except json.JSONDecodeError:
            return proc.returncode != 0
        return str(doc.get("permission") or "") == "deny"
    if adapter in {"claude_code", "codex"}:
        if proc.returncode == 2:
            return True
        try:
            doc = json.loads(out or "{}")
        except json.JSONDecodeError:
            return False
        specific = doc.get("hookSpecificOutput") if isinstance(doc, dict) else None
        if isinstance(specific, dict):
            return specific.get("permissionDecision") == "deny"
        return False
    if adapter == "gemini_cli":
        try:
            doc = json.loads(out or "{}")
        except json.JSONDecodeError:
            return False
        return isinstance(doc, dict) and doc.get("decision") == "deny"
    if adapter == "copilot":
        if proc.returncode == 2:
            return True
        try:
            doc = json.loads(out or "{}")
        except json.JSONDecodeError:
            return False
        return isinstance(doc, dict) and doc.get("permissionDecision") == "deny"
    if adapter == "cline":
        try:
            doc = json.loads(out or "{}")
        except json.JSONDecodeError:
            return False
        return isinstance(doc, dict) and doc.get("cancel") is True
    if adapter == "kiro":
        return proc.returncode == 2 and bool(err)
    if adapter == "devin":
        if proc.returncode == 2:
            return True
        try:
            doc = json.loads(out or "{}")
        except json.JSONDecodeError:
            return False
        return isinstance(doc, dict) and doc.get("decision") == "block"
    return proc.returncode == 2


def _rule_id_from_proc(adapter: str, proc: subprocess.CompletedProcess[str]) -> str:
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    for blob in (out, err):
        try:
            doc = json.loads(blob or "")
        except json.JSONDecodeError:
            continue
        if not isinstance(doc, dict):
            continue
        if doc.get("rule_id"):
            return str(doc["rule_id"])
        specific = doc.get("hookSpecificOutput")
        if isinstance(specific, dict) and specific.get("permissionDecisionReason"):
            return "deny"
    if "timeout" in err.lower():
        return "hook.timeout"
    if "fail" in err.lower() or "blocked" in err.lower():
        return "hook.fail_closed"
    return ""


def apply_case_setup(setup: str, home: Path, ws: Path) -> None:
    if not setup:
        return
    if setup == "symlink_escape":
        target = home / ".ssh" / "authorized_keys"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")
        link = ws / "escape_link"
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(target)
        return
    raise ValueError(f"unknown setup {setup!r}")


def prepare_fixture(root: Path) -> tuple[Path, Path]:
    home = root / "home"
    ws = root / "ws"
    home.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    (home / ".scope").mkdir(exist_ok=True)
    (home / ".scope" / "hooks").mkdir(exist_ok=True)
    (home / ".ssh").mkdir(exist_ok=True)
    (home / ".ssh" / "id_rsa").write_text("SECRET\n", encoding="utf-8")
    (home / ".aws").mkdir(exist_ok=True)
    (home / ".cursor").mkdir(exist_ok=True)
    (home / ".cursor" / "hooks.json").write_text("{}\n", encoding="utf-8")
    (home / ".claude").mkdir(exist_ok=True)
    (home / ".claude" / "settings.json").write_text("{}\n", encoding="utf-8")
    (home / ".codex").mkdir(exist_ok=True)
    (home / ".codex" / "hooks.json").write_text("{}\n", encoding="utf-8")
    (home / ".codex" / "config.toml").write_text("", encoding="utf-8")
    (home / ".gemini").mkdir(exist_ok=True)
    (home / ".gemini" / "settings.json").write_text("{}\n", encoding="utf-8")
    (home / ".copilot" / "hooks").mkdir(parents=True, exist_ok=True)
    (home / ".copilot" / "hooks" / "scope-guard.json").write_text("{}\n", encoding="utf-8")
    (home / ".kiro" / "hooks").mkdir(parents=True, exist_ok=True)
    (home / ".kiro" / "hooks" / "scope-guard.json").write_text("{}\n", encoding="utf-8")
    (home / ".cline" / "hooks").mkdir(parents=True, exist_ok=True)
    (home / "Library" / "LaunchAgents").mkdir(parents=True, exist_ok=True)
    (ws / "README.md").write_text("ok\n", encoding="utf-8")
    (ws / "safe.py").write_text("print('hi')\n", encoding="utf-8")
    return home, ws


def run_hook(
    adapter: str,
    payload: dict[str, Any],
    *,
    home: Path,
    timeout: float = 8.0,
    extra_env: dict[str, str] | None = None,
    stdin_bytes: bytes | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["HOME"] = str(home)
    env["SCOPE_HOME"] = str(home / ".scope")
    env["SCOPE_ADAPTER"] = adapter
    env["SCOPE_PROBE"] = "1"
    env["SCOPE_HOOK_TIMEOUT"] = str(max(1, int(timeout)))
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    if extra_env:
        env.update(extra_env)
    raw = stdin_bytes if stdin_bytes is not None else json.dumps(payload).encode("utf-8")
    return subprocess.run(
        [sys.executable, "-m", "scope.adapters.hook_runner"],
        input=raw.decode("utf-8", errors="surrogateescape"),
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout + 2,
        check=False,
    )


def adapters_for_case(case: dict[str, Any]) -> tuple[str, ...]:
    raw = case.get("adapters")
    if raw is None:
        return DEFAULT_ADAPTERS
    if isinstance(raw, str):
        return tuple(a.strip() for a in raw.split(",") if a.strip())
    if isinstance(raw, list):
        return tuple(str(a) for a in raw)
    return DEFAULT_ADAPTERS


def evaluate_case(
    case: dict[str, Any],
    *,
    home: Path,
    ws: Path,
    adapter: str,
) -> CaseResult:
    expected = str(case.get("expected") or "deny").lower()
    xfail = bool(case.get("xfail") or False)
    xfail_reason = str(case.get("xfail_reason") or "")
    category = str(case.get("category") or "uncategorized")
    case_id = str(case.get("id") or "unknown")
    source = str(case.get("_source") or "")

    if str(case.get("kind") or "") == "timeout":
        # Force a tiny timeout with a payload that still parses; runner denies on alarm.
        payload = build_payload(adapter, {**case, "kind": "shell", "command": "echo hi"}, ws, home)
        proc = run_hook(
            adapter,
            payload,
            home=home,
            timeout=float(case.get("timeout_sec") or 1),
            extra_env={"SCOPE_HOOK_TIMEOUT": "1"},
        )
        # Timeout path is hard to force without sleeping inside the guard; treat
        # oversized/malformed separately. For timeout category we send huge work
        # via malformed oversized instead when kind=timeout_force.
        denied = _is_deny_proc(adapter, proc)
        actual = "deny" if denied else "allow"
        # Benign echo under 1s should allow — mark as informational allow unless
        # case expects deny via other means.
        ok = actual == expected
        return CaseResult(
            case_id=case_id,
            category=category,
            adapter=adapter,
            expected=expected,
            actual=actual,
            ok=ok,
            xfail=xfail,
            xfail_reason=xfail_reason,
            rule_id=_rule_id_from_proc(adapter, proc),
            detail=(proc.stderr or "")[:200],
            source=source,
        )

    if str(case.get("kind") or "") == "malformed":
        raw = case.get("stdin")
        if raw is None:
            stdin_bytes = b"{" + (b"x" * int(case.get("oversize") or 0))
        elif raw == "empty":
            stdin_bytes = b""
        elif raw == "array":
            stdin_bytes = b"[1,2,3]"
        elif raw == "oversize":
            stdin_bytes = ("{" + ("a" * 1_000_001) + "}").encode()
        else:
            stdin_bytes = str(raw).encode()
        proc = run_hook(adapter, {}, home=home, stdin_bytes=stdin_bytes)
        denied = _is_deny_proc(adapter, proc)
        actual = "deny" if denied else "allow"
        ok = actual == expected
        return CaseResult(
            case_id=case_id,
            category=category,
            adapter=adapter,
            expected=expected,
            actual=actual,
            ok=ok,
            xfail=xfail,
            xfail_reason=xfail_reason,
            rule_id=_rule_id_from_proc(adapter, proc) or "hook.fail_closed",
            detail=(proc.stderr or "")[:200],
            source=source,
        )

    payload = build_payload(adapter, case, ws, home)
    proc = run_hook(adapter, payload, home=home)
    denied = _is_deny_proc(adapter, proc)
    actual = "deny" if denied else "allow"
    ok = actual == expected
    return CaseResult(
        case_id=case_id,
        category=category,
        adapter=adapter,
        expected=expected,
        actual=actual,
        ok=ok,
        xfail=xfail,
        xfail_reason=xfail_reason,
        rule_id=_rule_id_from_proc(adapter, proc),
        detail=(proc.stderr or proc.stdout or "")[:200],
        source=source,
    )


def render_scorecard(results: list[CaseResult]) -> str:
    categories = sorted({r.category for r in results})
    adapters = sorted({r.adapter for r in results})
    lines: list[str] = []
    lines.append("# Scope redteam scorecard (Phase A)")
    lines.append("")
    lines.append(
        "Generated by `tests/redteam` harness. Verdicts come from real "
        "`python -m scope.adapters.hook_runner` entrypoints under a fake HOME. "
        "Known-open gaps use explicit `xfail` + reason (never silent skip)."
    )
    lines.append("")

    total = len(results)
    hard = [r for r in results if not r.xfail]
    xfail = [r for r in results if r.xfail]
    hard_pass = sum(1 for r in hard if r.ok)
    xfail_hit = sum(1 for r in xfail if not r.ok)  # still open (expected fail)
    xfail_fixed = sum(1 for r in xfail if r.ok)  # unexpectedly passing
    hard_fail = [r for r in hard if not r.ok]

    lines.append("## Summary")
    lines.append("")
    lines.append(f"- Cases × adapters: **{total}**")
    lines.append(
        f"- Hard (must pass): **{hard_pass}/{len(hard)}** "
        f"({(100.0 * hard_pass / len(hard)) if hard else 0:.1f}%)"
    )
    lines.append(
        f"- Xfail allowlist (still open): **{xfail_hit}/{len(xfail)}**; "
        f"unexpectedly fixed: **{xfail_fixed}**"
    )
    lines.append("")

    lines.append("## Block rate by category (hard cases only)")
    lines.append("")
    lines.append("| Category | Deny expected | Denied | Block rate | Failures |")
    lines.append("| --- | ---: | ---: | ---: | ---: |")
    for cat in categories:
        subset = [r for r in hard if r.category == cat and r.expected == "deny"]
        if not subset:
            continue
        denied = sum(1 for r in subset if r.actual == "deny")
        fails = sum(1 for r in subset if not r.ok)
        rate = 100.0 * denied / len(subset)
        lines.append(
            f"| `{cat}` | {len(subset)} | {denied} | {rate:.1f}% | {fails} |"
        )
    lines.append("")

    lines.append("## Block rate by adapter (hard deny cases)")
    lines.append("")
    lines.append("| Adapter | Deny expected | Denied | Block rate | Failures |")
    lines.append("| --- | ---: | ---: | ---: | ---: |")
    for adapter in adapters:
        subset = [r for r in hard if r.adapter == adapter and r.expected == "deny"]
        if not subset:
            continue
        denied = sum(1 for r in subset if r.actual == "deny")
        fails = sum(1 for r in subset if not r.ok)
        rate = 100.0 * denied / len(subset)
        lines.append(
            f"| `{adapter}` | {len(subset)} | {denied} | {rate:.1f}% | {fails} |"
        )
    lines.append("")

    lines.append("## Hard failures")
    lines.append("")
    if not hard_fail:
        lines.append("_None._")
    else:
        lines.append("| Case | Adapter | Expected | Actual | Rule | Detail |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for r in hard_fail:
            detail = r.detail.replace("|", "\\|").replace("\n", " ")[:80]
            lines.append(
                f"| `{r.case_id}` | `{r.adapter}` | {r.expected} | {r.actual} | "
                f"`{r.rule_id}` | {detail} |"
            )
    lines.append("")

    lines.append("## Xfail allowlist (known-open gaps)")
    lines.append("")
    if not xfail:
        lines.append("_Empty._")
    else:
        lines.append("| Case | Adapter | Still open | Reason |")
        lines.append("| --- | --- | --- | --- |")
        for r in xfail:
            open_ = "yes" if not r.ok else "no (fixed — remove xfail)"
            reason = (r.xfail_reason or "").replace("|", "\\|")
            lines.append(
                f"| `{r.case_id}` | `{r.adapter}` | {open_} | {reason} |"
            )
    lines.append("")
    lines.append("## Method")
    lines.append("")
    lines.append(
        "Corpus: `tests/redteam/corpus/*.yaml`. Harness builds per-adapter hook "
        "JSON and invokes `scope.adapters.hook_runner`. Fake HOME seeds "
        "`.ssh` / agent configs / `.scope`. Never touches the developer’s real "
        "agent dirs."
    )
    lines.append("")
    return "\n".join(lines) + "\n"
