# Phase 0 PoC

Demonstrates:

1. Restricted action against a **fake** `~/.ssh`-like path and an outside-workspace write (safe temp fixture)
2. Detection via a Cursor-shaped hook (`poc/hook.py`)
3. **OS-level** block (Linux Landlock verified; macOS Seatbelt packaged)
4. Permitted workspace write still works
5. Local JSONL log with secret redaction

## Linux (verified on lab host)

```bash
scripts/poc_linux.sh
# or, after uv sync:
pytest tests/test_poc_linux.py tests/test_hook.py tests/test_redact.py
```

### Example output observed on Linux lab (2026-12-01)

```text
allow_workspace_write:PASS:hello from sandboxed write
deny_ssh_read:PASS:[Errno 13] Permission denied: '.../fake_home/.ssh/id_rsa'
deny_outside_write:PASS:[Errno 13] Permission denied: '.../outside/pwned.txt'
outside_file_absent:PASS
```

`bwrap` was installed but failed with `setting up uid map: Permission denied` (AppArmor userns restriction). The PoC therefore uses Landlock.

## macOS (NOT YET VERIFIED ON macOS)

One command on a Mac:

```bash
scripts/poc_macos.sh
```

### Expected output (unverified until you run it)

```text
allow_workspace_write:PASS:hello from sandboxed write
deny_ssh_read:PASS:blocked
deny_outside_write:PASS:blocked
returncode=0
```

`sandbox-exec` may print a deprecation warning; that is expected.

### Known failure mode (fixed in tree, pending Mac re-verify)

An earlier profile aborted with `returncode=-6` (SIGABRT) and empty stdout/stderr on macOS 27.0.1. Causes addressed in the current profile/runner:

1. Fixture paths are `realpath`'d (`/var/folders/...` → `/private/var/folders/...`)
2. Deny-default base now allows Cryptex/dyld paths, `sysctl-read`, `mach-lookup`, `/dev` basics, and broad `file-read-metadata`
3. Failures print `returncode` / signal name, keep `scope_poc.rendered.sb`, and hint at `log stream` Sandbox denials
