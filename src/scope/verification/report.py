"""Readable Markdown + JSON reports — redacted; no secret contents."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scope.activity.query import query_activity, summarize_activity
from scope.activity.redact import redact_obj
from scope.config.paths import ScopePaths
from scope.enforcement.probes import load_probe_results


def _reports_dir(paths: ScopePaths) -> Path:
    return paths.scope_home / "reports"


def build_report_payload(paths: ScopePaths) -> dict[str, Any]:
    verify = load_probe_results(paths) or {}
    last_scenarios_path = paths.scope_home / "last_scenarios.json"
    scenarios: dict[str, Any] = {}
    if last_scenarios_path.is_file():
        try:
            scenarios = json.loads(last_scenarios_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            scenarios = {"error": "corrupt last_scenarios.json"}

    activity_path = paths.logs_dir / "activity.jsonl"
    activity = query_activity(activity_path, limit=5000)
    summary = summarize_activity(activity)

    payload = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "verify": verify,
        "scenarios": scenarios,
        "activity_summary": summary,
        "activity_bad_lines": activity.lines_bad,
    }
    return redact_obj(payload)


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Scope report",
        "",
        f"Generated: `{payload.get('ts')}`",
        "",
        "## Last verification probes",
        "",
    ]
    verify = payload.get("verify") or {}
    outcomes = verify.get("outcomes") or []
    if not outcomes:
        lines.append("_No `last_verify.json` — run `scope verify`._")
    else:
        lines.append(f"Probe cache ts: `{verify.get('ts')}`")
        lines.append("")
        lines.append("| Probe | OK | Backend | Detail |")
        lines.append("| --- | --- | --- | --- |")
        for item in outcomes:
            if not isinstance(item, dict):
                continue
            detail = str(item.get("detail") or "").replace("|", "\\|")[:120]
            lines.append(
                f"| `{item.get('name')}` | {item.get('ok')} | {item.get('backend')} | {detail} |"
            )

    lines.extend(["", "## Named scenarios", ""])
    scenarios = payload.get("scenarios") or {}
    scen_list = scenarios.get("scenarios") or []
    if not scen_list:
        lines.append("_No `last_scenarios.json`._")
    else:
        for s in scen_list:
            if not isinstance(s, dict):
                continue
            lines.append(f"- **{s.get('name')}**: {'PASS' if s.get('ok') else 'FAIL'} — {s.get('detail')}")

    lines.extend(["", "## Activity summary", ""])
    summary = payload.get("activity_summary") or {}
    lines.append(f"- Events (window): **{summary.get('events', 0)}**")
    lines.append(f"- Blocked: **{summary.get('blocked', 0)}**")
    lines.append(f"- Bad JSONL lines skipped: **{payload.get('activity_bad_lines', 0)}**")
    by_type = summary.get("by_type") or {}
    if by_type:
        lines.append("- By type:")
        for k, v in sorted(by_type.items(), key=lambda kv: (-kv[1], kv[0])):
            lines.append(f"  - `{k}`: {v}")
    top = summary.get("top_rules") or []
    if top:
        lines.append("- Top rules:")
        for item in top:
            lines.append(f"  - `{item.get('rule_id')}`: {item.get('count')}")

    lines.extend(
        [
            "",
            "## Notes",
            "",
            "- Secrets are redacted; this report must never contain private key material.",
            "- `enforced-verified` labels require session probes — see `scope doctor` / `scope status`.",
            "",
        ]
    )
    return "\n".join(lines)


def write_report(paths: ScopePaths) -> tuple[Path, Path]:
    paths.ensure()
    out_dir = _reports_dir(paths)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    payload = build_report_payload(paths)
    md_path = out_dir / f"{stamp}.md"
    json_path = out_dir / f"{stamp}.json"
    md_path.write_text(render_markdown(payload), encoding="utf-8")
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    # Also refresh a stable "latest" pointer for convenience
    (out_dir / "latest.md").write_text(md_path.read_text(encoding="utf-8"), encoding="utf-8")
    (out_dir / "latest.json").write_text(json_path.read_text(encoding="utf-8"), encoding="utf-8")
    return md_path, json_path
