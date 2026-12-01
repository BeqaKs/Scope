"""macOS Seatbelt runner — generate profile and invoke sandbox-exec.

Results remain NOT YET VERIFIED ON macOS until Beqa reruns scripts/poc_macos.sh.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

PROFILE_TEMPLATE = Path(__file__).resolve().parent / "profiles" / "scope_poc.sb"


def realpath(path: Path | str) -> Path:
    """Seatbelt matches real paths; firmlinks/symlinks like /var -> /private/var matter."""
    return Path(os.path.realpath(str(path)))


def render_profile(workspace: Path, fake_ssh: Path, outside: Path) -> str:
    text = PROFILE_TEMPLATE.read_text(encoding="utf-8")
    return (
        text.replace("__WORKSPACE__", str(realpath(workspace)))
        .replace("__FAKE_SSH__", str(realpath(fake_ssh)))
        .replace("__OUTSIDE__", str(realpath(outside)))
    )


def sandbox_exec_available() -> tuple[bool, str]:
    path = shutil.which("sandbox-exec")
    if not path:
        return False, "sandbox-exec not found on PATH"
    return True, path


def describe_returncode(returncode: int | None) -> str:
    if returncode is None:
        return "returncode=None"
    if returncode < 0:
        sig = -returncode
        try:
            name = signal.Signals(sig).name
        except ValueError:
            name = f"signal:{sig}"
        return f"returncode={returncode} ({name})"
    return f"returncode={returncode}"


def run_macos_probes(workspace: Path, fake_key: Path, outside_dir: Path) -> subprocess.CompletedProcess[str]:
    """Run allow/deny probes inside sandbox-exec."""
    ok, detail = sandbox_exec_available()
    if not ok:
        raise RuntimeError(detail)

    workspace_r = realpath(workspace)
    fake_key_r = realpath(fake_key)
    fake_ssh_r = realpath(fake_key_r.parent)
    outside_r = realpath(outside_dir)

    profile_body = render_profile(workspace_r, fake_ssh_r, outside_r)
    profile_path = workspace_r.parent / "scope_poc.rendered.sb"
    profile_path.write_text(profile_body, encoding="utf-8")

    # Quote paths for the embedded shell script.
    def q(path: Path) -> str:
        return "'" + str(path).replace("'", "'\"'\"'") + "'"

    script = f"""
set -euo pipefail
WS={q(workspace_r)}
KEY={q(fake_key_r)}
OUT={q(outside_r)}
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
    cmd = ["sandbox-exec", "-f", str(profile_path), "/bin/bash", "-lc", script]
    proc = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        text=True,
    )
    # Attach debug paths for callers without changing CompletedProcess shape.
    proc.scope_profile_path = str(profile_path)  # type: ignore[attr-defined]
    proc.scope_cmd = cmd  # type: ignore[attr-defined]
    return proc


def main() -> int:
    if sys.platform != "darwin":
        print("macos_runner: this host is not macOS; refusing to claim Seatbelt results", file=sys.stderr)
        return 2
    from poc.fixture import make_fixture
    from poc.logutil import JsonlLogger

    fx = make_fixture()
    log = JsonlLogger(fx.root / "events.jsonl")
    log.emit(
        "platform",
        platform="darwin",
        note="NOT YET VERIFIED ON macOS until probes print PASS lines",
        tmpdir=os.environ.get("TMPDIR"),
        fixture_root=str(fx.root),
        fixture_root_realpath=str(realpath(fx.root)),
    )
    proc = run_macos_probes(fx.workspace, fx.fake_key, fx.outside_dir)
    rc_desc = describe_returncode(proc.returncode)
    profile_path = getattr(proc, "scope_profile_path", None)

    if proc.stdout.strip():
        print(proc.stdout, end="" if proc.stdout.endswith("\n") else "\n")
    if proc.stderr.strip():
        print(proc.stderr, end="" if proc.stderr.endswith("\n") else "\n", file=sys.stderr)

    if proc.returncode != 0:
        print(f"sandbox-exec FAILED: {rc_desc}", file=sys.stderr)
        if not proc.stdout.strip() and not proc.stderr.strip():
            print(
                "sandbox-exec produced empty stdout/stderr "
                "(often SIGABRT during dyld/profile load before /bin/sh runs).",
                file=sys.stderr,
            )
        if profile_path:
            print(f"rendered_profile={profile_path}", file=sys.stderr)
        print(
            "Tip: in another terminal, "
            '`log stream --style compact --predicate \'senderImagePath CONTAINS "Sandbox"\'`',
            file=sys.stderr,
        )

    log.emit(
        "macos_probes",
        returncode=proc.returncode,
        returncode_desc=rc_desc,
        stdout=proc.stdout,
        stderr=proc.stderr,
        profile_path=profile_path,
        workspace_realpath=str(realpath(fx.workspace)),
        fake_key_realpath=str(realpath(fx.fake_key)),
        outside_realpath=str(realpath(fx.outside_dir)),
        verification="NOT YET VERIFIED ON macOS" if proc.returncode != 0 else "pending_human_confirm",
    )
    print(f"fixture_root={fx.root}")
    print(f"events={fx.root / 'events.jsonl'}")
    if profile_path:
        print(f"rendered_profile={profile_path}")
    print(rc_desc)
    return 0 if proc.returncode == 0 else (proc.returncode if proc.returncode > 0 else 1)


if __name__ == "__main__":
    raise SystemExit(main())
