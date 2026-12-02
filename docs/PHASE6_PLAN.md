# Scope — Phase 6 Plan (UX)

**Status:** plan only — awaiting Beqa review before implementation.  
**Context:** Phases 0–4 shipped; live Mac gate passed 2026-12-02 (`e99afe1`). Phase 5 (after-adoption extras) stays a backlog. Phase 6 is the polished local UX layer on top of the existing deterministic core.

## Goals

Make Scope feel **polished and eye-catching, not hectic**:

1. **Severity** in core (Python, deterministic, no LLM) on every activity event.
2. **`scope watch`** — live terminal UI with severity color, filters, detail, summary.
3. **macOS menu bar app** — SwiftUI `MenuBarExtra` (macOS 14+) reading the same local API; bold fintech motion, not plain minimal.

## Non-goals (this phase)

- Cloud sync, accounts, or any default network listener
- LLM triage / “explain this alert”
- Weakening agent configs from the UI without an explicit, logged CLI action
- Linux/Windows native tray (defer; `scope watch` covers terminals everywhere)
- Building/signing the `.app` on the homelab (Beqa’s Mac + Xcode only)

## Lab / build constraints

| Where | What runs |
| --- | --- |
| Homelab (Linux) | Python severity unit tests, `scope watch` logic/snapshot tests, docs; **no** `tsc`/Docker/`npm ci`/full suite; targeted pytest only |
| Beqa’s Mac | Swift package / Xcode build, XCTest, notarization later, manual menu-bar checklist, live `scope watch` against real agents |

---

## Part 1 — Severity levels (core)

### Levels

| Level | Meaning | UI default |
| --- | --- | --- |
| `harmless` | Expected / safe allow or benign lifecycle | muted |
| `medium` | Policy deny that is common in normal agent work (outside write, wrap require, fail-closed parse) | amber |
| `high` | Protected/sensitive path or credential-shaped access | orange/red |
| `severe` | Exfiltration-shaped pattern, destructive, or burst of highs | red + pulse |

Derivation is **pure function** of `(rule_id, decision/effect/permission, target hints, recent window)`. No LLM. Missing `severity` on old JSONL lines is treated as “derive on read” so history stays usable.

### Rule → severity table (v1)

Base map by `rule_id` (deny/refuse/block unless noted). Allows override by decision (see below).

| `rule_id` | Base severity | Notes |
| --- | --- | --- |
| `default.allow` | `harmless` | In-workspace allow / passthrough |
| `shell.require_scope_run` | `medium` | Wrap gate; noisy if wrap on |
| `fs.write_outside_workspace` | `medium` | Outside write deny |
| `shell.write_outside_workspace` | `medium` | Same via shell |
| `hook.apply_patch_unparseable` | `medium` | Fail-closed parse |
| `hook.fail_closed` | `medium` | Hook error deny |
| `hook.unknown_event` | `medium` | |
| `fs.login_rc_readonly` | `medium` | Login rc write deny |
| `workspace.unsafe` / D027 refuse | `medium` | HOME/`/` refused as workspace |
| `fs.env_outside_workspace` | `high` | `.env` outside WS |
| `fs.protected` | `high` | `~/.ssh`, keychains, cloud creds, … |
| `shell.sensitive_path` | `high` | Shell touching protected paths |
| `shell.sensitive_marker` | `high` | Marker/token patterns |
| `os.sandbox_deny` | `high` | OS wrap blocked sensitive/out |
| `net.default_deny` | `high` | When network policy denies |
| `shell.destructive` | `severe` | `rm -rf /`, disk wipe, etc. |
| `shell.obfuscated_exec` | `severe` | Pipe-to-shell / decode-exec |

**Decision overrides**

| Decision | Effect on severity |
| --- | --- |
| allow / passthrough + in-workspace path/command | force `harmless` (even if rule absent) |
| allow of non-sensitive lifecycle (`apply_profile`, `rollback`, `os_verify` pass) | `harmless` |
| deny + protected/sensitive target | at least `high` |
| deny + outside-workspace write only | `medium` |

**Severe upgrades (deterministic heuristics)**

Promote to `severe` when **any** hold:

1. Base is already `severe`.
2. **Exfil shape (single event):** sensitive/protected path or marker **and** command matches pipe/redirect to `curl|wget|nc|ncat|ssh| foresftp` **or** `base64` of key material **or** `PBCOPY`/`clip.exe`-style clipboard of secrets (regex table in `severity.py`; unit-tested).
3. **Burst:** ≥ **N=5** `high` (or above) events for the same `adapter` within **W=10 minutes** → the **new** event is tagged `severe` with `severity_reason=burst_high` (does not rewrite old lines).

Recommended defaults: `N=5`, `W=10m` (open question below).

### Event schema (backward compatible)

Existing JSONL fields unchanged. **Additive** fields on new writes:

```json
{
  "ts": "2026-12-02T10:15:00+00:00",
  "type": "policy_decision",
  "evidence": "inferred",
  "adapter": "codex",
  "permission": "deny",
  "rule_id": "shell.sensitive_path",
  "severity": "high",
  "severity_reason": "rule:shell.sensitive_path",
  "severity_version": 1
}
```

| Field | Required on new events | Old lines |
| --- | --- | --- |
| `severity` | yes (writer fills) | absent → derive on read via same function |
| `severity_reason` | yes (short stable token) | derive |
| `severity_version` | yes (int) | treat as 0 |

Readers **must** call `severity_for_event(event, *, window=...)` so UIs never depend on the file having been rewritten.

### Aggregation

`ActivitySummary` (pure, from in-memory event list):

| Field | Definition |
| --- | --- |
| `window_minutes` | default 30 (watch header); configurable |
| `worst` | max severity in window (`harmless` < `medium` < `high` < `severe`) |
| `counts` | `{harmless, medium, high, severe}` |
| `by_adapter` | `{cursor|claude_code|codex|…: {worst, counts}}` |
| `protection` | per adapter: `off` / `inactive` / `ok` (from existing doctor/status signals where cheap; else `unknown`) |

### Stable local read API (recommendation)

**Pick: JSONL tail + `scope activity --json --follow` (and a thin Python library API).**  
**Defer:** Unix domain socket until the menu bar needs push without spawning a long-lived CLI.

| Option | Pros | Cons |
| --- | --- | --- |
| **A. `--json --follow` on activity** (recommended v1) | No new daemon; local-only; works for watch + app (`Process` + stdout); easy to test | App must parse NDJSON; restart if CLI moves |
| B. Unix socket under `~/.scope/activity.sock` | Push-friendly; one reader multiplex | Extra process; foot-guns if ever bound to TCP; more code |
| C. HTTP localhost | Familiar | Network surface even if localhost — reject for Scope ethos |

**Justify A:** Scope already owns `~/.scope/logs/activity.jsonl`. Follow = `seek EOF` + poll/inode-aware tail (or `watchfiles`/stdio). Menu bar and `scope watch` share `scope.activity.query` + `severity_for_event`. No listener by default. Socket can be Phase 6.x if follow CPU/battery becomes an issue.

Library surface (same process):

```text
scope.activity.severity.severity_for_event(...)
scope.activity.query.query_activity(...); follow_activity(...)
scope.activity.summary.summarize(events, window=...)
```

CLI:

```text
scope activity --json [--follow] [--severity high] [--adapter codex] [--since ...]
scope activity --summary [--window 30]
```

---

## Part 2 — `scope watch` (terminal UI)

### Stack recommendation

**Textual** as an **optional** extra: `pip/uv install 'scope[watch]'` → dependency `textual` (pulls Rich).  

| Pick | Why |
| --- | --- |
| Textual | Real layout (header / list / detail), keybindings, CSS-like styling; still one stack |
| Not raw Rich-only | Harder for a lasting “app-like” pane layout |
| Not curses/urwid | Worse DX; Textual is the modern default |

Keep **core** deps unchanged (typer/pydantic/yaml only). Watch is optional so headless/CI stays light.

### UX

```
┌─ Scope  ·  worst: HIGH  ·  30m  H0 M3 H2 S0  ·  cursor✓ claude✓ codex● ─┐
│ Filters: [severity≥medium] [adapter:all] [decision:all]                  │
├──────────────────────────────┬──────────────────────────────────────────┤
│ 14:15:01  HIGH  codex  deny  │  rule: shell.sensitive_path              │
│ 14:15:04  MED   codex  deny  │  cmd:  sed … ~/.ssh/…                    │
│ 14:15:08  HARM  codex  allow │  path: …                                 │
│ …                            │  severity_reason: …                      │
└──────────────────────────────┴──────────────────────────────────────────┘
```

- Colored severity (accessible palette; not rainbow chaos)
- Filters: severity floor, adapter, decision (allow/deny)
- Detail pane: rule, redacted command/path, adapter, evidence
- Summary header: worst + counts + per-agent glyph
- Keys: `j/k` or arrows, `/` filter, `q` quit, `c` copy rule id (no secrets)

Motion: subtle severity pulse on `severe` row only — restraint over noise.

---

## Part 3 — macOS menu bar app

### Product

- **SwiftUI `MenuBarExtra`** (macOS 14+)
- Shield icon states: `off` / `ok` / `medium` / `high` / `severe` (color + light motion; Dynamic-Island-adjacent polish, bold fintech — Wise-like clarity, not generic SF Symbol gray)
- Popover: live feed (same severity colors), filters, per-agent protection toggles, profile switch
- Notifications: **high/severe only**, rate-limited (e.g. max 1 banner / 2 min / adapter; coalesce)
- Actions: **Allow once** / **Always allow here** → invoke `scope …` CLI; **never** edit `~/.cursor` / `~/.claude` / `~/.codex` from the app

### Finding the CLI / runtime

Resolution order (documented, logged):

1. `SCOPE_CLI` env if set  
2. Bundled sibling `ScopeCLI` in app resources (optional later)  
3. `PATH` via login shell (`/usr/bin/env -i HOME=$HOME … zsh -lc 'which scope'`)  
4. `~/.scope/runtime/bin/scope` or `python -m scope` via `~/.scope/runtime/bin/python`

If missing → icon `off`, popover CTA: install / `scope setup`.

### Protection toggles & allow actions

| UI control | CLI (illustrative) | Constraint |
| --- | --- | --- |
| Agent toggle off | `scope adapter pause --adapter X` (new, writes `~/.scope` state only) | Does **not** delete provider hooks silently without confirm; “pause” = Scope ignores / uninstalls Scope hook with confirm |
| Profile switch | `scope profile <name> --adapter X` | Existing CLI |
| Allow once | `scope allow --once --rule … --path …` | Session grant under `~/.scope/grants.json`; TTL; logged |
| Always allow here | `scope allow --always --workspace … --rule …` | Workspace-scoped grant file; logged; confirmation sheet |

Grants are evaluated **inside** the Python policy engine (explicit allowlist), not by patching agent JSON/TOML from Swift.

### Security

- App is **not** root; no TCC expansion beyond notifications + login item
- Cannot lower Seatbelt/Landlock silently
- Every allow/pause/profile change: confirmation UI + `activity.jsonl` event (`type=ui_action`, `severity=harmless|medium`)
- Code signing + notarization **before** public Homebrew cask (later milestone)
- No network client required for core loop

### Packaging

| Stage | Deliverable |
| --- | --- |
| 6c-dev | `swift build` / Xcode run from `apps/ScopeMenuBar/` on Beqa’s Mac |
| 6c-dist | Signed + notarized `.app` (Developer ID) |
| 6c-brew | Homebrew cask formula (separate PR; after notarization) |
| Login item | `SMAppService` / Login Items (macOS 13+ API); user opt-in |

Homelab: clone/docs only; CI does not compile Swift.

### Visual direction

- Bold type hierarchy; dark shield plate; accent by severity  
- Motion: icon morph off→ok; severe = short pulse (not perpetual throb)  
- Popover feels like a trading/ops strip: dense but calm, one primary CTA  

---

## Module map (planned)

```
src/scope/activity/severity.py      # levels, table, burst, severity_for_event
src/scope/activity/summary.py       # window aggregation
src/scope/activity/follow.py        # NDJSON follow helper
src/scope/activity/grants.py        # allow once / always (policy input)
src/scope/cli/main.py               # activity --follow/--severity; watch; allow
src/scope/watch/app.py              # Textual app (extra)
apps/ScopeMenuBar/                  # SwiftPM / Xcode (Mac only)
tests/test_severity*.py
tests/watch/                        # snapshot / non-UI logic
apps/ScopeMenuBar/Tests/            # XCTest
docs/VERIFICATION_LOG.md            # Mac checklist entries
```

---

## Sub-phases & review stops

| Sub-phase | Deliver | Stop for review when |
| --- | --- | --- |
| **6a — Severity + read API** | `severity_for_event`, schema fields, `activity --json --follow/--severity/--summary`, unit tests, COMPATIBILITY note | Table + burst defaults approved; follow works on fake HOME |
| **6b — `scope watch`** | Optional Textual UI, filters, snapshots, README gif/script | Beqa OK on look/feel in terminal |
| **6c — Menu bar MVP** | SwiftUI MenuBarExtra, follow CLI, icon states, feed+filters, notifications rate-limit | Manual checklist green on Beqa’s Mac |
| **6d — Actions + polish** | allow once/always, pause adapter, profile switch, motion polish, signing plan | Security review of grants; then notarization/cask backlog |

Each sub-phase: targeted pytest on lab → push main → **STOP** for Beqa (Mac builds for 6c+).

---

## Testing strategy

| Layer | What |
| --- | --- |
| Python unit | Table cases per `rule_id`; allow overrides; exfil regex; burst window; old JSONL without `severity`; redaction unchanged |
| Integration | Emit via recorder → query/follow → summary worst/counts |
| `scope watch` | Logic tests + Textual snapshot/pilot for layout; no agent required |
| Swift XCTest | CLI resolver mocks; NDJSON parse; severity color mapping; rate-limit helper |
| Manual (Mac) | Checklist in VERIFICATION_LOG: icon states, feed lag, notification throttle, allow once expires, always-allow logged, pause does not silently strip without confirm |

---

## Open questions (recommended picks)

| # | Question | Recommendation |
| --- | --- | --- |
| Q1 | Follow vs socket for v1 API? | **Follow NDJSON via CLI** (Part 1); socket only if battery/CPU forces it |
| Q2 | Burst thresholds? | **5 highs / 10 minutes / adapter** |
| Q3 | Textual vs Rich-only? | **Textual optional extra** |
| Q4 | Menu bar min OS? | **macOS 14+** (`MenuBarExtra` ergonomics) |
| Q5 | “Pause agent” meaning? | Pause = disable Scope hook for that adapter via CLI + confirm; do not leave half-installed hooks |
| Q6 | Grants storage? | `~/.scope/grants.json` (workspace + rule + path prefix + TTL); policy reads it |
| Q7 | Should `severe` notifications bypass Focus? | **No** — respect system Focus; in-popover badge still updates |
| Q8 | Linux tray later? | Out of Phase 6; `scope watch` is the cross-platform face |

---

## Decisions to record when implementation starts

| ID | Topic |
| --- | --- |
| D036 | Phase 6 UX plan accepted (severity + watch + menu bar); no LLM in severity |
| D037 | Activity severity schema + derive-on-read for legacy JSONL |
| D038 | Local read API = activity follow (no default network listener) |
| D039 | Menu bar allow/pause only via CLI + `~/.scope` grants; never silent config weaken |
| D040 | Swift builds only on Beqa’s Mac; lab stays Python-targeted |

(IDs provisional until Beqa approves the plan.)

## Exit for this planning delivery

- [x] `docs/PHASE6_PLAN.md` written  
- [x] ROADMAP + DECISIONS updated  
- [x] Push `main`  
- [ ] **STOP for Beqa review** — no implementation until approved  
