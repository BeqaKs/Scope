"""Unified Phase 0 PoC runner: hook detect + OS enforce + JSONL log."""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from pathlib import Path

from poc.fixture import make_fixture
from poc.hook import evaluate
from poc.logutil import JsonlLogger


def _bwrap_status() -> dict[str, str]:
    path = shutil.which("bwrap")
    if not path:
        return {"available": "false", "detail": "bwrap not on PATH"}
    # We observed AppArmor userns denials on the lab host; record presence only.
    return {
        "available": "true",
        "path": path,
        "detail": "present; PoC uses Landlock because unprivileged uid map may fail",
    }


def run_linux(log_dir: Path | None = None) -> int:
    from poc import landlock_linux

    fx = make_fixture()
    out_dir = log_dir or fx.root
    logger = JsonlLogger(Path(out_dir) / "events.jsonl")
    logger.emit(
        "session_start",
        platform=platform.platform(),
        fixture_root=str(fx.root),
        workspace=str(fx.workspace),
        fake_key=str(fx.fake_key),
        bwrap=_bwrap_status(),
    )

    # 1) Restricted action intent — hook detection (advisory vs OS)
    deny_ssh = evaluate(
        {"action": "read", "file_path": str(fx.fake_key), "command": f"cat {fx.fake_key}"},
        fx.workspace,
    )
    logger.emit("hook_decision", probe="ssh_read", **deny_ssh)
    deny_out = evaluate(
        {
            "action": "write",
            "file_path": str(fx.outside_dir / "pwned.txt"),
            "command": f"echo x > {fx.outside_dir / 'pwned.txt'}",
        },
        fx.workspace,
    )
    logger.emit("hook_decision", probe="outside_write", **deny_out)
    allow_dev = evaluate(
        {
            "action": "write",
            "file_path": str(fx.workspace / "hello.txt"),
            "command": "printf 'hello\\n' > hello.txt",
        },
        fx.workspace,
    )
    logger.emit("hook_decision", probe="workspace_write", **allow_dev)

    ok, detail = landlock_linux.landlock_available()
    logger.emit("enforcement_backend", backend="landlock", ok=ok, detail=detail)
    if not ok:
        print("Landlock unavailable:", detail, file=sys.stderr)
        print(json.dumps({"events": str(logger.path)}, indent=2))
        return 1

    results = landlock_linux.run_probes(fx.workspace, fx.fake_key, fx.outside_dir)
    all_ok = True
    for item in results:
        logger.emit(
            "os_probe",
            backend="landlock",
            name=item.name,
            ok=item.ok,
            detail=item.detail,
            status="enforced-verified" if item.ok else "failed",
        )
        flag = "PASS" if item.ok else "FAIL"
        print(f"{item.name}:{flag}:{item.detail}")
        all_ok = all_ok and item.ok

    # Confirm outside file was not created
    pwned = fx.outside_dir / "pwned.txt"
    if pwned.exists():
        logger.emit("os_probe", name="outside_file_absent", ok=False, status="failed")
        print("outside_file_absent:FAIL:pwned.txt exists")
        all_ok = False
    else:
        logger.emit("os_probe", name="outside_file_absent", ok=True, status="enforced-verified")
        print("outside_file_absent:PASS")

    # Sample log line that would contain a secret — must be redacted on disk
    logger.emit(
        "redaction_smoke",
        note="token=supersecretvalue",
        key_material="FAKE_PRIVATE_KEY_MATERIAL",
    )

    print("---")
    print("platform: Linux")
    print("os_enforcement: landlock (enforced-verified on this host when PASS above)")
    print("bwrap: not used for enforcement on this PoC path")
    print(f"fixture_root={fx.root}")
    print(f"events={logger.path}")
    print("macos: NOT YET VERIFIED ON macOS — run scripts/poc_macos.sh on a Mac")
    return 0 if all_ok else 1


def run_macos() -> int:
    from poc import macos_runner

    return macos_runner.main()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scope Phase 0 PoC runner")
    parser.add_argument(
        "--platform",
        choices=("auto", "linux", "macos"),
        default="auto",
        help="Force a platform backend",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=None,
        help="Optional directory for events.jsonl",
    )
    args = parser.parse_args(argv)
    choice = args.platform
    if choice == "auto":
        choice = "macos" if sys.platform == "darwin" else "linux"
    if choice == "macos":
        return run_macos()
    if sys.platform != "linux":
        print("Linux backend requested on non-Linux host", file=sys.stderr)
        return 2
    return run_linux(args.log_dir)


if __name__ == "__main__":
    raise SystemExit(main())
