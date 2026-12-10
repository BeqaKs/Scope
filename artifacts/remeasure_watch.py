#!/usr/bin/env python3
"""Re-measure scope watch under a PTY against the fake 50k activity log."""
from __future__ import annotations

import json
import os
import pty
import signal
import subprocess
import time
from pathlib import Path

FAKE = Path("/tmp/scope-release-readiness-fake-home")
SCOPE_HOME = FAKE / (chr(46) + "scope")
LOG = SCOPE_HOME / "logs" / "activity.jsonl"
REPORT = Path("/Users/you/DEV/Scope/artifacts/watch-remeasure.json")
APP = Path("/Users/you/DEV/Scope/macos/dist/ScopeBar.app/Contents/MacOS/ScopeBar")


def ps_tree_metrics(root_pid: int) -> list[dict]:
    out = subprocess.check_output(
        ["ps", "-o", "pid=,ppid=,pcpu=,rss=,command=", "-ax"], text=True
    )
    rows = []
    by_pid = {}
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        pid, ppid, pcpu, rss, cmd = (
            int(parts[0]),
            int(parts[1]),
            float(parts[2]),
            int(parts[3]),
            parts[4],
        )
        by_pid[pid] = {
            "pid": pid,
            "ppid": ppid,
            "pcpu": pcpu,
            "rss_kib": rss,
            "cmd": cmd,
        }
    # Collect root + descendants.
    wanted = {root_pid}
    changed = True
    while changed:
        changed = False
        for pid, row in by_pid.items():
            if row["ppid"] in wanted and pid not in wanted:
                wanted.add(pid)
                changed = True
    for pid in sorted(wanted):
        if pid in by_pid:
            rows.append(by_pid[pid])
    return rows


def measure(label: str, bar_pid: int, watch_pid: int, seconds: float = 8.0) -> dict:
    samples = []
    end = time.time() + seconds
    while time.time() < end:
        bar = None
        try:
            out = subprocess.check_output(
                ["ps", "-o", "pid=,pcpu=,rss=,command=", "-p", str(bar_pid)], text=True
            ).strip()
            if out:
                p = out.split(None, 3)
                bar = {
                    "pid": int(p[0]),
                    "pcpu": float(p[1]),
                    "rss_kib": int(p[2]),
                    "cmd": p[3],
                }
        except subprocess.CalledProcessError:
            bar = None
        tree = ps_tree_metrics(watch_pid)
        # Prefer the heaviest non-script node as the real watch process.
        watch_best = None
        for row in tree:
            if "scope" in row["cmd"] or "python" in row["cmd"]:
                if watch_best is None or row["rss_kib"] > watch_best["rss_kib"]:
                    watch_best = row
        if watch_best is None and tree:
            watch_best = max(tree, key=lambda r: r["rss_kib"])
        samples.append({"bar": bar, "watch_tree": tree, "watch_best": watch_best})
        time.sleep(1.0)

    def agg(key_path: str) -> dict:
        vals = []
        for s in samples:
            node = s["bar"] if key_path == "bar" else s["watch_best"]
            if node:
                vals.append(node)
        if not vals:
            return {"error": "no samples"}
        return {
            "pcpu_avg": round(sum(v["pcpu"] for v in vals) / len(vals), 3),
            "pcpu_max": round(max(v["pcpu"] for v in vals), 3),
            "rss_kib_avg": int(sum(v["rss_kib"] for v in vals) / len(vals)),
            "rss_kib_max": max(v["rss_kib"] for v in vals),
            "rss_mib_avg": round(sum(v["rss_kib"] for v in vals) / len(vals) / 1024, 2),
            "rss_mib_max": round(max(v["rss_kib"] for v in vals) / 1024, 2),
            "samples": len(vals),
            "last_cmd": vals[-1].get("cmd"),
        }

    return {"label": label, "ScopeBar": agg("bar"), "scope_watch": agg("watch")}


def main() -> int:
    assert LOG.exists(), f"missing log {LOG}"
    env = os.environ.copy()
    env["HOME"] = str(FAKE)
    env["SCOPE_HOME"] = str(SCOPE_HOME)
    env["TERM"] = "xterm-256color"

    subprocess.run(["pkill", "-f", str(APP)], check=False)
    time.sleep(0.4)

    bar = subprocess.Popen(
        [str(APP)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    time.sleep(1.5)

    master, slave = pty.openpty()
    watch = subprocess.Popen(
        ["scope", "watch", "--log", str(LOG)],
        env=env,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
    )
    os.close(slave)
    time.sleep(2.0)

    idle = measure("idle_with_50k_log", bar.pid, watch.pid, seconds=8.0)

    # Burst append while measuring.
    with LOG.open("a", encoding="utf-8") as fh:
        for i in range(2000):
            sev = "high" if i % 100 == 0 else "harmless"
            perm = "deny" if sev == "high" else "allow"
            rule = "shell.sensitive_path" if sev == "high" else "shell.ok"
            fh.write(
                json.dumps(
                    {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "adapter": "cursor",
                        "permission": perm,
                        "rule_id": rule,
                        "severity": sev,
                        "command": f"echo remeasure-{i}",
                        "reason": f"remeasure {i}",
                    },
                    separators=(",", ":"),
                )
                + "\n"
            )
        fh.flush()

    load = measure("during_2k_append_follow", bar.pid, watch.pid, seconds=10.0)

    # Confirm ScopeBar still holds the log open.
    try:
        lsof = subprocess.check_output(["lsof", "-p", str(bar.pid)], text=True, stderr=subprocess.DEVNULL)
        bar_lsof = str(LOG) in lsof
    except subprocess.CalledProcessError:
        bar_lsof = False

    report = {
        "bar_pid": bar.pid,
        "watch_pid": watch.pid,
        "bar_alive": bar.poll() is None,
        "watch_alive": watch.poll() is None,
        "bar_lsof_log": bar_lsof,
        "idle": idle,
        "load": load,
        "watch_tree_sample": ps_tree_metrics(watch.pid)[:10],
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))

    for proc in (watch, bar):
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    try:
        os.close(master)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
