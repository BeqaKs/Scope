# Scope

**Autonomy, within boundaries.**

Local-first security companion for AI coding agents (Cursor first).  
License: Apache 2.0 · Status: **Phase 1** (foundation)

## Quick start (< 5 minutes)

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
scope setup          # default: Balanced profile; backs up Cursor config first
scope status         # honest agent / hook / OS labels
scope profile strict # or balanced | autonomous
scope rollback       # restore pre-Scope Cursor config
scope uninstall      # same restore + clear Scope state
```

No YAML required for the happy path. Scope never silently overwrites Cursor config: it backups under `~/.scope/backups/` first, then merges.

## What Phase 1 does / does not do

**Does:** detect Cursor, merge hooks + sandbox hints, three profiles, backup/rollback/uninstall, honest status.

**Does not:** OS-wrap the Cursor app process, claim hook-only blocks as OS enforcement, or implement Phase 2 runtime protection beyond the installed Cursor hook.

OS filesystem boundaries remain the Phase 0 PoC (`scripts/poc_macos.sh` / `scripts/poc_linux.sh`) — **enforced-verified** on macOS 27.0.1 Seatbelt and Linux Landlock (2026-12-01).

**Usability note:** Seatbelt deny-default can block bash reading `~/.profile`. Tracked for later when Scope wraps shells.

## Docs

| Doc | Purpose |
| --- | --- |
| [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md) | Product definition |
| [docs/PHASE1_PLAN.md](docs/PHASE1_PLAN.md) | Phase 1 plan |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | Coverage matrix |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architecture |
| [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) | Threat model |
| [docs/DECISIONS.md](docs/DECISIONS.md) | ADRs |
| [poc/README.md](poc/README.md) | Enforcement PoC |

## Tests

```bash
# Phase 1 + PoC (targeted; uses fake HOME — never the lab ~/.cursor)
pytest tests/test_phase1_cli.py tests/test_backup.py tests/test_hooks_merge.py \
  tests/test_profiles.py tests/test_cursor_guard.py \
  tests/test_poc_linux.py tests/test_hook.py tests/test_redact.py tests/test_poc_macos.py
```
