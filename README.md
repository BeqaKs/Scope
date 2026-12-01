# Scope

**Autonomy, within boundaries.**

Local-first security companion for AI coding agents (Cursor first).  
License: Apache 2.0 · Status: **Phase 2** (runtime protection — awaiting review)

## Quick start

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
scope setup                 # Balanced; backs up ~/.cursor first
scope status                # honest agent / hook / OS labels
scope verify                # safe OS probes in a temp fixture
scope run -w . -- pytest -q # example: run under Seatbelt/Landlock
scope rollback              # restore pre-Scope Cursor config
```

## Phase 2 in one line

Deterministic policy engine + fail-closed Cursor hook + OS wrap (`scope run` / `scope verify`) for FS boundaries. No LLM in authorize path. Managed Cursor keys live under `~/.scope/managed/`, not inside Cursor JSON.

## Docs

See `docs/` — especially `COMPATIBILITY.md`, `THREAT_MODEL.md`, `DECISIONS.md`, `ROADMAP.md`.

## Tests

```bash
pytest tests/test_phase1_cli.py tests/test_phase2_os.py tests/test_policy.py \
  tests/test_backup.py tests/test_hooks_merge.py tests/test_profiles.py \
  tests/test_cursor_guard.py tests/test_poc_linux.py tests/test_hook.py \
  tests/test_redact.py tests/test_poc_macos.py
```

Uses fake HOME / temp fixtures only — never real `~/.cursor` or real credentials in automated tests.
