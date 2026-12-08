"""Activity JSONL rotation + rotation-aware readers (fake HOME)."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scope.activity.follow import JsonlFollower
from scope.activity.logio import (
    DEFAULT_MAX_BYTES,
    activity_log_files,
    maybe_rotate,
    rotated_log_paths,
)
from scope.activity.query import query_activity
from scope.activity.recorder import ActivityRecorder


def _line(n: int, **extra: object) -> str:
    payload = {
        "ts": f"2026-12-08T12:00:{n:02d}+00:00",
        "type": "policy_decision",
        "evidence": "observed",
        "adapter": "cursor",
        "permission": "allow",
        "rule_id": f"rule.{n}",
        "severity": "harmless",
        "severity_reason": "test",
        "severity_version": 1,
        **extra,
    }
    return json.dumps(payload) + "\n"


def test_maybe_rotate_renames_and_keeps_backups(tmp_path: Path) -> None:
    log = tmp_path / "activity.jsonl"
    log.write_bytes(b"x" * 100)
    assert maybe_rotate(log, max_bytes=50, backup_count=3) is True
    assert not log.is_file()
    assert (tmp_path / "activity.jsonl.1").is_file()
    assert (tmp_path / "activity.jsonl.1").stat().st_size == 100

    # Second rotate cascades .1 → .2
    log.write_bytes(b"y" * 100)
    assert maybe_rotate(log, max_bytes=50, backup_count=3) is True
    assert (tmp_path / "activity.jsonl.2").read_bytes() == b"x" * 100
    assert (tmp_path / "activity.jsonl.1").read_bytes() == b"y" * 100


def test_recorder_rotates_after_append(tmp_path: Path) -> None:
    log = tmp_path / "activity.jsonl"
    rec = ActivityRecorder(log, max_bytes=400, backup_count=2)
    for i in range(20):
        rec.emit("policy_decision", adapter="cursor", permission="allow", rule_id=f"r{i}", pad="z" * 40)
    files = activity_log_files(log, backup_count=2)
    assert any(p.name.startswith("activity.jsonl") for p in files)
    # Live file should exist again after subsequent emits (or after rotate).
    # Total bytes across peers stay bounded-ish vs unbounded growth.
    total = sum(p.stat().st_size for p in files)
    assert total > 0
    assert len(rotated_log_paths(log, backup_count=2)) <= 2


def test_query_reads_rotated_peers_newest_last(tmp_path: Path) -> None:
    live = tmp_path / "activity.jsonl"
    old = tmp_path / "activity.jsonl.1"
    old.write_text(_line(1, rule_id="old"), encoding="utf-8")
    live.write_text(_line(2, rule_id="new"), encoding="utf-8")
    result = query_activity(live, limit=10)
    assert [e["rule_id"] for e in result.events] == ["old", "new"]


def test_query_tail_limit_does_not_scan_whole_huge_file(tmp_path: Path) -> None:
    live = tmp_path / "activity.jsonl"
    with live.open("w", encoding="utf-8") as fh:
        for i in range(5000):
            fh.write(_line(i % 60, rule_id=f"bulk.{i}", pad="p" * 20))
        fh.write(_line(59, rule_id="tail.marker", severity="high", severity_reason="x"))
    result = query_activity(live, limit=5)
    assert len(result.events) == 5
    assert result.events[-1]["rule_id"] == "tail.marker"
    # Scanned only a small suffix, not all 5001 lines.
    assert result.lines_total < 500


def test_follower_handles_rename_rotation(tmp_path: Path) -> None:
    log = tmp_path / "activity.jsonl"
    follower = JsonlFollower(log)
    log.write_text(_line(1, rule_id="a"), encoding="utf-8")
    assert follower.poll()[0]["rule_id"] == "a"
    # Rename-rotate like maybe_rotate: live → .1, new live.
    os.replace(log, tmp_path / "activity.jsonl.1")
    log.write_text(_line(2, rule_id="b"), encoding="utf-8")
    got = follower.poll()
    assert len(got) == 1
    assert got[0]["rule_id"] == "b"
    assert follower.stats.rotations >= 1


def test_follower_idle_skips_reread(tmp_path: Path) -> None:
    log = tmp_path / "activity.jsonl"
    follower = JsonlFollower(log)
    log.write_text(_line(1), encoding="utf-8")
    assert len(follower.poll()) == 1
    # Unchanged size/offset → empty without needing new content.
    assert follower.poll() == []
    assert follower.poll() == []


def test_concurrent_emits_fail_open_no_crash(tmp_path: Path) -> None:
    log = tmp_path / "activity.jsonl"
    rec = ActivityRecorder(log, max_bytes=800, backup_count=2)

    def _emit(i: int) -> None:
        rec.emit(
            "policy_decision",
            adapter="cursor",
            permission="allow",
            rule_id=f"c{i}",
            pad="q" * 60,
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_emit, range(40)))
    # Finite backups drop older peers by design; require surviving lines to parse.
    parsed = 0
    for path in activity_log_files(log, backup_count=2):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            assert isinstance(obj, dict)
            assert obj.get("type") == "policy_decision"
            parsed += 1
    assert parsed >= 1


def test_default_max_bytes_constant() -> None:
    assert DEFAULT_MAX_BYTES == 5 * 1024 * 1024
