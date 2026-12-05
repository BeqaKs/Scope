# Scope — Roadmap

## Phase 0 — Research & feasibility (this delivery)

- [x] Study Cursor / Claude Code / Codex security docs
- [x] Study macOS Seatbelt/ES/TCC and network options
- [x] Review competitors (Promptfoo, Garak, Adrian, Pipelock, newer)
- [x] Threat model + architecture + compatibility matrix
- [x] PoC with OS-enforced block + tests + JSONL redaction
- [x] Human review gate (approved 2026-12-01: D002/D003/D004; macOS Seatbelt enforced-verified)

**Exit:** at least one meaningful restriction genuinely enforced (Linux Landlock + macOS Seatbelt verified).

## Phase 1 — Foundation

See detailed plan: [`PHASE1_PLAN.md`](./PHASE1_PLAN.md).

- [x] Package + Typer CLI (`setup|status|profile|rollback|uninstall`)
- [x] Local `~/.scope/` state, backups, hooks
- [x] Cursor detect / merge / backup / rollback (fake-HOME tested)
- [x] Profiles: balanced (default), autonomous, strict
- [x] Honest status labels
- [x] Human review gate (Mac fake-HOME verified at f180c82; Phase 2 approved)

**Exit:** install / configure / restore without manual config edits.

## Phase 2 — Runtime protection

- [x] Deterministic policy engine (no LLM)
- [x] Cursor hook → policy, fail-closed
- [x] Protected paths + dangerous-op pairing with OS wrap
- [x] Seatbelt (macOS) / Landlock (Linux) via `scope run` / `scope verify`
- [x] Network: OS-deny where enforceable; else unsupported
- [x] JSONL activity with redaction; observed vs inferred
- [x] Side manifest for managed Cursor keys (no `_scopeManaged*` in Cursor files)
- [x] **Human review gate** (Mac hardlink scenarios green at `3b4a7a5`; Phase 3 approved)

**Exit:** normal development works; selected restricted ops demonstrably fail at OS level.

## Phase 3 — Activity & verification

See [`PHASE3_PLAN.md`](./PHASE3_PLAN.md).

- [x] History of allow/deny with reasons (`scope activity` / `scope log`)
- [x] `scope doctor` install/integrity checks (probe-gated honesty)
- [x] Named `scope verify` scenarios (builtin YAML + `~/.scope/scenarios/`)
- [x] Readable reports (`scope report` → `~/.scope/reports/`)
- [x] Opt-in shell wrap via `scope run` (D017)
- [x] **Human review gate** (Beqa approved 2026-12-01; Phase 4 proceeded)

## Phase 4 — Multi-agent

- [x] Shared adapter interface; Cursor refactored; activity `adapter` field
- [x] Claude Code adapter (PreToolUse merge, preserve deny/ask, rollback fixtures)
- [x] Codex adapter (detect CLI+app; tighten-only config.toml; optional hooks)
- [x] Standardized events + COMPATIBILITY multi-adapter matrix
- [x] Fake-HOME scenarios (`p4.*`); live sessions recorded in [`VERIFICATION_LOG.md`](./VERIFICATION_LOG.md)
- [x] D033: Codex `/hooks` trust detection + apply_patch matcher/parse (fixture-tested)
- [x] D034: HooksFile-shaped `hooks.json` + `statusMessage` (fixture-tested)
- [x] D035: Codex rollback ignores Scope `hooks.state` trust drift
- [x] **Human review gate** (2026-12-02 Beqa Mac @ `e99afe1`: Codex 0.173 trusted hook denied `~/.ssh` + outside write, allowed in-workspace `apply_patch`; Claude Code 2.1.259 denied protected/outside writes, allowed in-workspace write — see VERIFICATION_LOG)

## Phase 6 — UX (Scope the knight)

See [`PHASE6_PLAN.md`](./PHASE6_PLAN.md) and [`SEVERITY.md`](./SEVERITY.md).  
Identity: **Scope** — a pixel-art knight looking through a scope (OSS, playful motion) — **not** bold fintech chrome. Art deferred; **6c not a blocker**.

- [x] **6a** Severity levels + `docs/SEVERITY.md` + JSONL fields + derive-on-read + `severity.toml` + `scope activity --min-severity` (lab unit-tested; review stop)
- [x] **Pre-6b install packaging (D039/D041):** Scope Guard / `scope-guard`, `1.0.0rc3`, `Formula/scope-guard.rb` for `beqaks/tap`, Trusted Publishing workflow, INSTALL docs (Beqa still cuts tags, pushes tap, configures PyPI publishers)
- [x] **6a review gate** — Beqa Mac-verified (2026-12-02)
- [x] **6b** `scope watch` (Textual) — live feed, filters, ASCII/pixel knight idle + shield on deny (lab pytest + pilot; Mac-verified)
- [x] **6b review gate** — Beqa approved (2026-12-02)
- [ ] **6c** Pixel-art assets (deferred / non-blocking; Beqa sources art)
- [x] **6d** macOS MenuBarExtra — SwiftPM `macos/ScopeBar/` + build/run scripts + `doctor`/`status --json` (Swift **build/test on Beqa’s Mac**; lab wrote sources only)
- [ ] **6d review gate** ← Beqa builds/runs ScopeBar on Mac before 6e
- [ ] **6e** Polish / demo GIF / signing plan / launch docs
- [ ] **Human review gate** ← after each implemented sub-phase

## Phase 5 — After adoption (backlog)

- Custom policies
- MCP security (compose with tools like Pipelock rather than clone)
- Python SDK / LangGraph
- Optional hosted team features (explicit opt-in)
- Linux/Windows tray (if needed; `scope watch` is the cross-platform face)
