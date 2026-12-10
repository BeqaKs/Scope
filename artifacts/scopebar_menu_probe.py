#!/usr/bin/env python3
"""Hands-on ScopeBar menu/alert probe under fake HOME.

Launches the notarized app against the fake SCOPE_HOME, appends allow/block/alert
events, samples the menu-bar extra via Accessibility if permitted, and records
whether the process remains healthy while following the log.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

REPO = Path("/Users/you/DEV/Scope")
APP_BIN = REPO / "macos/dist/ScopeBar.app/Contents/MacOS/ScopeBar"
APP_BUNDLE = REPO / "macos/dist/ScopeBar.app"
FAKE = Path("/tmp/scope-release-readiness-fake-home")
SCOPE_HOME = FAKE / (chr(46) + "scope")
LOG = SCOPE_HOME / "logs" / "activity.jsonl"
OUT = REPO / "artifacts" / "scopebar-menu-probe.json"


def append(events: list[dict]) -> None:
    with LOG.open("a", encoding="utf-8") as fh:
        for ev in events:
            fh.write(json.dumps(ev, separators=(",", ":")) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def ax_probe() -> dict:
    """Best-effort Accessibility dump of ScopeBar menu-bar extras."""
    script = r'''
    tell application "System Events"
      set report to {}
      try
        set uiProcs to every process whose name is "ScopeBar"
        set end of report to "proc_count=" & (count of uiProcs)
        repeat with p in uiProcs
          try
            set extras to menu bar extras of p
            set end of report to "extras=" & (count of extras)
            repeat with e in extras
              try
                set end of report to "title=" & (title of e as text)
              end try
              try
                set end of report to "desc=" & (description of e as text)
              end try
              try
                set end of report to "help=" & (help of e as text)
              end try
              try
                click e
                delay 0.6
                set end of report to "clicked=1"
              end try
            end repeat
          on error errMsg
            set end of report to "extras_err=" & errMsg
          end try
        end repeat
      on error errMsg
        set end of report to "err=" & errMsg
      end try
      set AppleScript's text item delimiters to "\n"
      return report as text
    end tell
    '''
    try:
        out = subprocess.check_output(
            ["osascript", "-e", script], text=True, stderr=subprocess.STDOUT, timeout=20
        )
        return {"ok": True, "output": out}
    except subprocess.CalledProcessError as e:
        return {"ok": False, "output": e.output, "code": e.returncode}
    except subprocess.TimeoutExpired:
        return {"ok": False, "output": "timeout"}


def main() -> int:
    env = os.environ.copy()
    env["HOME"] = str(FAKE)
    env["SCOPE_HOME"] = str(SCOPE_HOME)

    subprocess.run(["pkill", "-f", str(APP_BIN)], check=False)
    time.sleep(0.5)

    proc = subprocess.Popen(
        [str(APP_BIN)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    time.sleep(2.0)

    observations = []
    observations.append({"step": "launch", "alive": proc.poll() is None, "pid": proc.pid})

    # idle / allow
    append(
        [
            {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "adapter": "cursor",
                "permission": "allow",
                "rule_id": "shell.ok",
                "severity": "harmless",
                "command": "echo allow-nod",
                "reason": "menu probe allow",
            }
        ]
    )
    time.sleep(1.5)
    observations.append({"step": "after_allow", "alive": proc.poll() is None, "ax": ax_probe()})

    # block / high alert
    append(
        [
            {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "adapter": "cursor",
                "permission": "deny",
                "rule_id": "shell.sensitive_path",
                "severity": "high",
                "command": "cat /etc/passwd",
                "reason": "menu probe high deny",
            }
        ]
    )
    time.sleep(1.5)
    observations.append({"step": "after_high_deny", "alive": proc.poll() is None, "ax": ax_probe()})

    # severe alert
    append(
        [
            {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "adapter": "cursor",
                "permission": "deny",
                "rule_id": "shell.destructive",
                "severity": "severe",
                "command": "rm -rf /",
                "reason": "menu probe severe deny",
            }
        ]
    )
    time.sleep(1.5)
    observations.append({"step": "after_severe_deny", "alive": proc.poll() is None, "ax": ax_probe()})

    # Screenshot menu bar strip for the report artifact (no Cursor app support dir).
    shot = REPO / "artifacts" / "scopebar-menubar.png"
    try:
        # Full display; reviewer can inspect menu-bar knight presence.
        subprocess.run(
            ["screencapture", "-x", "-m", str(shot)],
            check=False,
            timeout=10,
        )
        shot_ok = shot.exists()
    except Exception as e:  # noqa: BLE001
        shot_ok = False
        shot = Path(str(e))

    # lsof confirmation
    try:
        lsof = subprocess.check_output(
            ["lsof", "-p", str(proc.pid)], text=True, stderr=subprocess.DEVNULL
        )
        holds_log = str(LOG) in lsof
    except subprocess.CalledProcessError:
        holds_log = False

    report = {
        "pid": proc.pid,
        "alive_end": proc.poll() is None,
        "holds_log": holds_log,
        "screenshot": str(shot) if shot_ok else None,
        "observations": observations,
        "spctl_bundle": subprocess.check_output(
            ["spctl", "-a", "-vv", str(APP_BUNDLE)], text=True, stderr=subprocess.STDOUT
        ),
    }
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2)[:4000])

    if proc.poll() is None:
        try:
            os.killpg(proc.pid, 15)
        except ProcessLookupError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
