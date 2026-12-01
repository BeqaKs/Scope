# Scope — Phase 3 Plan (Activity & verification)

Approved to start after Mac hardlink verification at `3b4a7a5` (2026-12-01).

## Goals

1. **Activity history** — query redacted JSONL with filters; never print secrets.
2. **Doctor** — install/hook/manifest/sandbox/profile/verify/hardlink checks with honest labels.
3. **Named verify scenarios** — built-in YAML + `~/.scope/scenarios/`; fake HOME only.
4. **Reports** — Markdown + JSON under `~/.scope/reports/` from last verify + activity summary.
5. **Opt-in shell wrap** — Cursor `beforeShellExecution` may rewrite to `scope run` when enabled; probe-gated labels; rollback safe.
6. **Scenarios + `scripts/scenarios_macos.sh`** for every new surface.

## Non-goals

- Phase 4 multi-agent adapters
- Wrapping the Cursor app process itself
- LLM in authorize path
- Full builds / Docker

## Decisions to record

| ID | Topic |
| --- | --- |
| D017 | Opt-in `wrap_shell_via_scope_run` (default off); `updatedCommand` rewrite when enabled |
| D018 | `scope activity` reads JSONL; corrupt lines skipped + counted |
| D019 | Named verify scenarios are temp-fixture only; never real `~/.cursor` |
| D020 | Doctor never upgrades a label to `enforced-verified` without session probes |

## Module map

```
src/scope/activity/{recorder,redact,query}.py
src/scope/verification/{doctor,scenarios,report,builtin_scenarios/}.py
src/scope/cli/main.py          # activity|doctor|verify|report + wrap flag on setup/profile
tests/scenarios/test_phase3_*.py
```

## Exit for review

- Targeted pytest green on Linux lab
- `scripts/scenarios_macos.sh` extended; Beqa runs on Mac
- Docs: ROADMAP Phase 3, README, COMPATIBILITY, THREAT_MODEL, DECISIONS
- Push main; STOP before Phase 4
