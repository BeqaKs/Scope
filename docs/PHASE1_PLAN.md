# Scope — Phase 1 Plan (Foundation)

Phase 0 review approved 2026-12-01. Implementation in progress / delivered on `main`.

## Goal

A developer can install Scope locally, point it at Cursor, apply a profile, see honest status, and roll back — without hand-editing JSON.

## Non-goals

- Full OS wrapping of the Cursor app process
- Claude Code / Codex adapters (Phase 4)
- Network MITM proxy
- GUI
- Claiming enforced-verified without probes

## Deliverables

1. `pyproject.toml` packaging as `scope` with Typer CLI entrypoint  
2. `src/scope/` skeleton: `core`, `adapters/cursor`, `config`, `activity`, `cli`  
3. Local config under `~/.scope/` (or XDG) — profiles, backups, logs  
4. Commands:
   - `scope setup` — detect Cursor, backup, apply Balanced
   - `scope status` — coverage matrix using Phase 0 labels
   - `scope profile balanced|autonomous|strict`
   - `scope rollback`
   - `scope uninstall`
5. Cursor adapter:
   - Read `~/.cursor/hooks.json`, `sandbox.json`, `permissions.json` and project `.cursor/*`
   - Merge Scope hooks without destroying unrelated hooks
   - Backup tarball/dir before write
6. Unit tests for merge/backup/rollback; integration tests with temp HOME fixtures  
7. Docs update: README quickstart (<5 minutes), known limits

## Task breakdown

| ID | Task | Depends on | Acceptance |
| --- | --- | --- | --- |
| P1-1 | Scaffold package + `uv sync` + `scope --help` | Review | Help lists commands |
| P1-2 | Config paths + profile YAML/JSON schema (Pydantic) | P1-1 | Invalid profile fails validation |
| P1-3 | Backup/restore library | P1-1 | Round-trip restores bytes |
| P1-4 | Cursor detector | P1-1 | Detects fixture Cursor dirs; clean message if missing |
| P1-5 | Hook merger | P1-3 | Existing hooks preserved; Scope block idempotent |
| P1-6 | Apply Balanced defaults | P1-2..5 | Writes hooks + conservative sandbox hints; backup exists |
| P1-7 | `status` reporter | P1-6 | Prints agent/hook/OS columns; no false green |
| P1-8 | `rollback` / `uninstall` | P1-6 | Restores pre-setup files |
| P1-9 | README + limitations | P1-8 | External dry-run follows docs |
| P1-10 | Optional: call Phase 0 verify probes from `scope status --verify` | P1-7 | Reuses `poc` logic or promoted module |

## Dependencies

- Phase 0 review sign-off (especially D002 Cursor-first, Seatbelt acceptance)
- uv on developer machines
- No root required
- macOS verification of PoC by Beqa before advertising macOS enforced-verified

## Risks

| Risk | Mitigation |
| --- | --- |
| Breaking user’s Cursor hooks | Backup first; merge; rollback tested |
| Over-claiming sandbox | Status uses COMPATIBILITY labels |
| Homelab OOM during tests | Targeted pytest only; no Docker |
| Cursor schema drift | Pin docs URLs; defensive parsing |

## Exit criteria

1. `uv sync && scope setup` works on a fixture HOME in CI/local  
2. Balanced profile applied without manual JSON edits  
3. `scope rollback` restores prior config  
4. `scope status` distinguishes advisory vs configured-unverified  
5. Docs list what is **not** enforced yet  
6. No Phase 2 features sneak in
