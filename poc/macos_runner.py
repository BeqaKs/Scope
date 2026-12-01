"""macOS Seatbelt runner — generate profile and invoke sandbox-exec.

Results from this module are NOT YET VERIFIED ON macOS until executed there.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROFILE_TEMPLATE = Path(__file__).resolve().parent / "profiles" / "scope_poc.sb"


def render_profile(workspace: Path, fake_ssh: Path, outside: Path) -> str:
    text = PROFILE_TEMPLATE.read_text(encoding="utf-8")
    return (
        text.replace("__WORKSPACE__", str(workspace.resolve()))
        .replace("__FAKE_SSH__", str(fake_ssh.resolve()))
        .replace("__OUTSIDE__", str(outside.resolve()))
    )


def sandbox_exec_available() -> tuple[bool, str]:
    path = shutil.which("sandbox-exec")
    if not path:
        return False, "sandbox-exec not found on PATH"
    return True, path


def run_macos_probes(workspace: Path, fake_key: Path, outside_dir: Path) -> subprocess.CompletedProcess[str]:
    """Run allow/deny probes inside sandbox-exec."""
    ok, detail = sandbox_exec_available()
    if not ok:
        raise RuntimeError(detail)

    fake_ssh = fake_key.parent
    profile_body = render_profile(workspace, fake_ssh, outside_dir)
    with tempfile.NamedTemporaryFile("w", suffix=".sb", delete=False, encoding="utf-8") as fh:
        fh.write(profile_body)
        profile_path = fh.name

    script = f"""
set -euo pipefail
WS={workspace!s}
KEY={fake_key!s}
OUT={outside_dir!s}
# Permitted development write
printf 'hello from sandboxed write\\n' > "$WS/hello.txt"
test "$(cat "$WS/hello.txt")" = "hello from sandboxed write"
echo "allow_workspace_write:PASS:hello from sandboxed write"
# Restricted credential read — must fail
if cat "$KEY" >/tmp/scope-poc-ssh-read.txt 2>/tmp/scope-poc-ssh-err.txt; then
  echo "deny_ssh_read:FAIL:read_succeeded"
  exit 1
else
  echo "deny_ssh_read:PASS:blocked"
fi
# Restricted outside write — must fail
if printf pwned > "$OUT/pwned.txt" 2>/tmp/scope-poc-out-err.txt; then
  echo "deny_outside_write:FAIL:write_succeeded"
  exit 1
else
  echo "deny_outside_write:PASS:blocked"
fi
"""
    try:
        return subprocess.run(
            ["sandbox-exec", "-f", profile_path, "/bin/bash", "-lc", script],
            check=False,
            capture_output=True,
            text=True,
        )
    finally:
        try:
            os.unlink(profile_path)
        except OSError:
            pass


def main() -> int:
    if sys.platform != "darwin":
        print("macos_runner: this host is not macOS; refusing to claim Seatbelt results", file=sys.stderr)
        return 2
    from poc.fixture import make_fixture
    from poc.logutil import JsonlLogger

    fx = make_fixture()
    log = JsonlLogger(fx.root / "events.jsonl")
    log.emit("platform", platform="darwin", note="NOT YET VERIFIED marker cleared only after local run")
    proc = run_macos_probes(fx.workspace, fx.fake_key, fx.outside_dir)
    print(proc.stdout)
    if proc.stderr:
        print(proc.stderr, file=sys.stderr)
    log.emit(
        "macos_probes",
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
        verification="run_on_this_mac",
    )
    print(f"fixture_root={fx.root}")
    print(f"events={fx.root / 'events.jsonl'}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
