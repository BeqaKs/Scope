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

## macOS — enforced-verified (2026-12-01)

Verified by Beqa on **macOS 27.0.1 (build 26A434), Apple Silicon**, commit `0857abc`.

```bash
scripts/poc_macos.sh
```

### Observed output

```text
allow_workspace_write:PASS:hello from sandboxed write
deny_ssh_read:PASS:blocked
deny_outside_write:PASS:blocked
returncode=0
```

`sandbox-exec` may print a deprecation warning; that is expected.

**Usability note (Phase 1+):** the same deny-default Seatbelt run blocked bash reading `~/.profile` (`Operation not permitted`). Login-shell rc files need an explicit allow (or non-login shell) when Scope wraps agent shells later.

### Earlier failure (resolved)

An earlier profile aborted with `returncode=-6` (SIGABRT). Fixed with Cryptex/dyld paths, sysctl/mach, metadata traversal, and `realpath` for `/var/folders`.
