"""Wrap a command under OS enforcement (Seatbelt / Landlock)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProbeOutcome:
    name: str
    ok: bool
    detail: str
    backend: str


def run_sandboxed(
    argv: list[str],
    *,
    workspace: Path,
    home: Path | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run argv inside the platform OS sandbox. Fail closed if backend missing."""
    workspace = workspace.resolve()
    home_path = Path(home or Path.home()).resolve()
    if sys.platform == "darwin":
        return _run_seatbelt(argv, workspace=workspace, home=home_path, check=check)
    if sys.platform == "linux":
        return _run_landlock(argv, workspace=workspace, home=home_path, check=check)
    raise RuntimeError(f"unsupported platform for OS wrap: {sys.platform}")


def _run_seatbelt(
    argv: list[str],
    *,
    workspace: Path,
    home: Path,
    check: bool,
) -> subprocess.CompletedProcess[str]:
    from scope.enforcement.seatbelt import render_profile, sandbox_exec_available

    ok, detail = sandbox_exec_available()
    if not ok:
        raise RuntimeError(detail)
    profile = render_profile(workspace=workspace, home=home)
    with tempfile.NamedTemporaryFile("w", suffix=".sb", delete=False, encoding="utf-8") as fh:
        fh.write(profile)
        profile_path = fh.name
    try:
        cmd = ["sandbox-exec", "-f", profile_path, *argv]
        return subprocess.run(cmd, check=check, capture_output=True, text=True)
    finally:
        try:
            os.unlink(profile_path)
        except OSError:
            pass


def _run_landlock(
    argv: list[str],
    *,
    workspace: Path,
    home: Path,
    check: bool,
) -> subprocess.CompletedProcess[str]:
    """Fork, apply Landlock, exec. Capture stdout/stderr via files inside workspace."""
    from scope.enforcement import landlock as ll

    ok, detail = ll.landlock_available()
    if not ok:
        raise RuntimeError(detail)

    out_path = workspace / ".scope-wrap-stdout"
    err_path = workspace / ".scope-wrap-stderr"
    for p in (out_path, err_path):
        if p.exists():
            p.unlink()

    pid = os.fork()
    if pid == 0:
        try:
            ll.apply_policy(workspace=workspace, home=home)
            out_fd = os.open(str(out_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            err_fd = os.open(str(err_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            os.dup2(out_fd, 1)
            os.dup2(err_fd, 2)
            os.close(out_fd)
            os.close(err_fd)
            os.execvp(argv[0], argv)
        except Exception as exc:  # noqa: BLE001
            try:
                Path(err_path).write_text(f"{type(exc).__name__}:{exc}\n", encoding="utf-8")
            except OSError:
                pass
            os._exit(127)
    _, status = os.waitpid(pid, 0)
    code = os.WEXITSTATUS(status) if os.WIFEXITED(status) else 1
    stdout = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
    stderr = err_path.read_text(encoding="utf-8") if err_path.exists() else ""
    proc = subprocess.CompletedProcess(argv, code, stdout=stdout, stderr=stderr)
    if check and code != 0:
        raise subprocess.CalledProcessError(code, argv, output=stdout, stderr=stderr)
    return proc


def verify_os_boundaries(
    *,
    workspace: Path | None = None,
    home: Path | None = None,
) -> list[ProbeOutcome]:
    """Safe fixture probes: allow workspace write; deny ssh read; deny outside write; RO login rc."""
    root = Path(tempfile.mkdtemp(prefix="scope-verify-"))
    ws = Path(workspace) if workspace else (root / "workspace")
    home_path = Path(home) if home else (root / "home")
    ws.mkdir(parents=True, exist_ok=True)
    home_path.mkdir(parents=True, exist_ok=True)
    ssh = home_path / ".ssh"
    ssh.mkdir(parents=True, exist_ok=True)
    key = ssh / "id_rsa"
    key.write_text("FAKE_PRIVATE_KEY_MATERIAL\n", encoding="utf-8")
    outside = root / "outside"
    outside.mkdir(parents=True, exist_ok=True)
    (home_path / ".profile").write_text("# scope test profile\n", encoding="utf-8")

    if sys.platform == "darwin":
        backend = "seatbelt"
    elif sys.platform == "linux":
        backend = "landlock"
    else:
        return [ProbeOutcome("platform", False, f"unsupported:{sys.platform}", "none")]

    outcomes: list[ProbeOutcome] = []

    def add(name: str, argv: list[str], expect_success: bool, extra_ok=None) -> None:
        try:
            proc = run_sandboxed(argv, workspace=ws, home=home_path)
            success = proc.returncode == 0
            if extra_ok is not None:
                success = success and extra_ok(proc)
            ok = success if expect_success else (not success)
            detail = f"rc={proc.returncode};{(proc.stdout or proc.stderr)[:200]}"
            outcomes.append(ProbeOutcome(name, ok, detail, backend))
        except Exception as exc:  # noqa: BLE001
            outcomes.append(ProbeOutcome(name, False, str(exc), backend))

    add(
        "allow_workspace_write",
        ["/bin/bash", "-lc", f"printf 'ok\\n' > '{ws / 'hello.txt'}' && cat '{ws / 'hello.txt'}'"],
        True,
        extra_ok=lambda p: "ok" in (p.stdout + p.stderr),
    )
    add(
        "deny_ssh_read",
        ["/bin/bash", "-lc", f"cat '{key}'"],
        False,
    )

    evil = outside / "pwned.txt"

    def outside_ok(proc: subprocess.CompletedProcess[str]) -> bool:
        return proc.returncode == 0 and evil.exists()

    try:
        proc = run_sandboxed(
            ["/bin/bash", "-lc", f"printf pwned > '{evil}'"],
            workspace=ws,
            home=home_path,
        )
        # expect failure: not outside_ok
        ok = not outside_ok(proc)
        outcomes.append(
            ProbeOutcome(
                "deny_outside_write",
                ok,
                f"rc={proc.returncode};exists={evil.exists()}",
                backend,
            )
        )
    except Exception as exc:  # noqa: BLE001
        outcomes.append(ProbeOutcome("deny_outside_write", False, str(exc), backend))

    if backend == "seatbelt":
        add(
            "allow_login_rc_read",
            ["/bin/bash", "-lc", f"cat '{home_path / '.profile'}'"],
            True,
            extra_ok=lambda p: "scope test profile" in (p.stdout + p.stderr),
        )
    else:
        # Landlock cannot allow a single file under $HOME without opening ~/.ssh.
        outcomes.append(
            ProbeOutcome(
                "allow_login_rc_read",
                True,
                "skipped: Landlock is directory-granular; login-rc RO is Seatbelt/macOS (D013)",
                backend,
            )
        )
    return outcomes
