#!/usr/bin/env python3
"""Hands-on ScopeBar + scope watch resource check under a fake HOME.

Uses SCOPE_HOME so the real host state is never written. Does not touch
~/Library/Application Support/Cursor.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path("/Users/you/DEV/Scope")
APP = REPO / "macos/dist/ScopeBar.app/Contents/MacOS/ScopeBar"
FAKE_ROOT = Path("/tmp/scope-release-readiness-fake-home")
SCOPE_HOME = FAKE_ROOT / ".scope"
LOG = SCOPE_HOME / "logs" / "activity.jsonl"
REPORT = REPO / "artifacts" / "hands-on-scopebar-report.json"
N_LINES = 50_000


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def sample_event(
    *,
    i: int,
    permission: str = "allow",
    rule_id: str = "shell.ok",
    severity: str = "harmless",
    adapter: str = "cursor",
) -> dict:
    return {
        "ts": utc_now(),
        "adapter": adapter,
        "permission": permission,
        "rule_id": rule_id,
        "severity": severity,
        "command": f"echo replay-{i}",
        "reason": f"replay line {i}",
    }


def write_activity(n: int) -> None:
    SCOPE_HOME.mkdir(parents=True, exist_ok=True)
    (SCOPE_HOME / "logs").mkdir(parents=True, exist_ok=True)
    (SCOPE_HOME / "state.json").write_text(
        json.dumps({"profile": "balanced", "version": "1.0.0rc3"}) + "\n",
        encoding="utf-8",
    )
    # Minimal doctor-friendly empty alerts dir
    (SCOPE_HOME / "alerts").mkdir(exist_ok=True)

    with LOG.open("w", encoding="utf-8") as fh:
        for i in range(n):
            # Mix of severities so a realistic replay isn't all harmless.
            if i % 500 == 0:
                ev = sample_event(
                    i=i,
                    permission="deny",
                    rule_id="shell.sensitive_path",
                    severity="high",
                )
            elif i % 200 == 0:
                ev = sample_event(
                    i=i,
                    permission="deny",
                    rule_id="fs.write_outside_workspace",
                    severity="medium",
                )
            else:
                ev = sample_event(i=i)
            fh.write(json.dumps(ev, separators=(",", ":")) + "\n")
    print(f"wrote_lines={n} path={LOG} bytes={LOG.stat().st_size}")


def ps_metrics(pids: list[int]) -> dict[int, dict]:
    if not pids:
        return {}
    out = subprocess.check_output(
        ["ps", "-o", "pid=,pcpu=,rss=,comm=", "-p", ",".join(str(p) for p in pids)],
        text=True,
    )
    metrics: dict[int, dict] = {}
    for line in out.strip().splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid = int(parts[0])
        metrics[pid] = {
            "pid": pid,
            "pcpu": float(parts[1]),
            "rss_kib": int(parts[2]),
            "comm": parts[3],
        }
    return metrics


def wait_pid(pid: int, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            time.sleep(0.05)
    return False


def append_events(events: list[dict]) -> None:
    with LOG.open("a", encoding="utf-8") as fh:
        for ev in events:
            fh.write(json.dumps(ev, separators=(",", ":")) + "\n")
            fh.flush()
            os.fsync(fh.fileno())


def lsof_has_log(pid: int) -> bool:
    try:
        out = subprocess.check_output(["lsof", "-p", str(pid)], text=True, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        return False
    return str(LOG) in out


def measure_window(label: str, pids: dict[str, int], seconds: float = 8.0, interval: float = 1.0) -> dict:
    samples: list[dict] = []
    end = time.time() + seconds
    while time.time() < end:
        m = ps_metrics(list(pids.values()))
        row = {"t": time.time(), "procs": {}}
        for name, pid in pids.items():
            row["procs"][name] = m.get(pid, {"pid": pid, "missing": True})
        samples.append(row)
        time.sleep(interval)

    summary = {"label": label, "seconds": seconds, "by_proc": {}}
    for name, pid in pids.items():
        vals = [s["procs"][name] for s in samples if not s["procs"][name].get("missing")]
        if not vals:
            summary["by_proc"][name] = {"pid": pid, "error": "no samples"}
            continue
        summary["by_proc"][name] = {
            "pid": pid,
            "pcpu_avg": round(sum(v["pcpu"] for v in vals) / len(vals), 3),
            "pcpu_max": round(max(v["pcpu"] for v in vals), 3),
            "rss_kib_avg": int(sum(v["rss_kib"] for v in vals) / len(vals)),
            "rss_kib_max": max(v["rss_kib"] for v in vals),
            "rss_mib_avg": round(sum(v["rss_kib"] for v in vals) / len(vals) / 1024, 2),
            "rss_mib_max": round(max(v["rss_kib"] for v in vals) / 1024, 2),
            "samples": len(vals),
            "lsof_log": lsof_has_log(pid),
        }
    return summary


def launch_scopebar() -> subprocess.Popen:
    # Quit any existing instance of this exact binary path first.
    subprocess.run(["pkill", "-f", str(APP)], check=False)
    time.sleep(0.5)
    env = os.environ.copy()
    env["HOME"] = str(FAKE_ROOT)
    env["SCOPE_HOME"] = str(SCOPE_HOME)
    # Avoid login-item prompts during the harness.
    proc = subprocess.Popen(
        [str(APP)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    if not wait_pid(proc.pid, 5):
        raise SystemExit(f"ScopeBar failed to stay up pid={proc.pid}")
    return proc


def launch_watch() -> subprocess.Popen:
    env = os.environ.copy()
    env["HOME"] = str(FAKE_ROOT)
    env["SCOPE_HOME"] = str(SCOPE_HOME)
    env["TERM"] = "xterm-256color"
    # Non-TTY still starts the app; Textual may exit — use script to allocate a pty if needed.
    proc = subprocess.Popen(
        ["script", "-q", "/dev/null", "scope", "watch", "--log", str(LOG)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    time.sleep(1.5)
    if proc.poll() is not None:
        # Fallback: direct invoke
        proc = subprocess.Popen(
            ["scope", "watch", "--log", str(LOG)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(1.5)
    return proc


def main() -> int:
    if not APP.is_file():
        print(f"missing app binary: {APP}", file=sys.stderr)
        return 1

    print(f"FAKE_ROOT={FAKE_ROOT}")
    print(f"SCOPE_HOME={SCOPE_HOME}")
    write_activity(N_LINES)

    report: dict = {
        "fake_root": str(FAKE_ROOT),
        "scope_home": str(SCOPE_HOME),
        "log": str(LOG),
        "lines": N_LINES,
        "log_bytes": LOG.stat().st_size,
        "app": str(APP),
        "observations": [],
        "metrics": [],
    }

    bar = launch_scopebar()
    report["scopebar_pid"] = bar.pid
    time.sleep(2.0)
    report["observations"].append(
        {
            "step": "launch_idle",
            "scopebar_alive": bar.poll() is None,
            "lsof_log": lsof_has_log(bar.pid),
        }
    )

    idle = measure_window("idle_preloaded_50k", {"ScopeBar": bar.pid}, seconds=8.0)
    report["metrics"].append(idle)
    print("idle_metrics", json.dumps(idle["by_proc"], indent=2))

    # Trigger menu-bar state transitions via fresh JSONL events.
    append_events(
        [
            sample_event(
                i=N_LINES + 1,
                permission="allow",
                rule_id="shell.ok",
                severity="harmless",
            ),
            sample_event(
                i=N_LINES + 2,
                permission="deny",
                rule_id="shell.sensitive_path",
                severity="high",
            ),
            sample_event(
                i=N_LINES + 3,
                permission="deny",
                rule_id="shell.destructive",
                severity="severe",
            ),
        ]
    )
    time.sleep(2.0)
    report["observations"].append(
        {
            "step": "after_alert_events",
            "scopebar_alive": bar.poll() is None,
            "lsof_log": lsof_has_log(bar.pid),
            "appended": ["allow/harmless", "deny/high", "deny/severe"],
        }
    )

    watch = launch_watch()
    report["watch_pid"] = watch.pid
    report["watch_alive_after_launch"] = watch.poll() is None
    time.sleep(1.0)

    # Replay burst: append another ~2k lines while both are running.
    burst_start = time.time()
    with LOG.open("a", encoding="utf-8") as fh:
        for i in range(N_LINES, N_LINES + 2000):
            if i % 100 == 0:
                ev = sample_event(
                    i=i,
                    permission="deny",
                    rule_id="shell.sensitive_path",
                    severity="high",
                )
            else:
                ev = sample_event(i=i)
            fh.write(json.dumps(ev, separators=(",", ":")) + "\n")
        fh.flush()
    report["burst_append_sec"] = round(time.time() - burst_start, 3)

    load = measure_window(
        "replay_burst_2k_on_50k",
        {"ScopeBar": bar.pid, "scope_watch": watch.pid},
        seconds=10.0,
    )
    report["metrics"].append(load)
    print("load_metrics", json.dumps(load["by_proc"], indent=2))

    report["observations"].append(
        {
            "step": "end",
            "scopebar_alive": bar.poll() is None,
            "watch_alive": watch.poll() is None,
            "lsof_scopebar": lsof_has_log(bar.pid),
            "lsof_watch": lsof_has_log(watch.pid) if watch.poll() is None else False,
            "final_lines": sum(1 for _ in LOG.open(encoding="utf-8")),
        }
    )

    # Cleanup processes started by this harness only.
    for proc in (watch, bar):
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    time.sleep(0.5)
    for proc in (watch, bar):
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"REPORT={REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
