# Scope — Phase 6 Plan (UX)

**Status:** plan **approved** (Beqa). **6a/6b Mac-verified.** **6d sources shipped** — stop for Beqa Mac build/review before 6e. **6c** still deferred.  
**Design direction (Beqa, 2026-12-02):** **not** bold fintech. Mascot is simply **Scope** — a pixel-art knight looking through a scope — playful, memorable, OSS-friendly. Art deferred (Beqa sources); **6c is not a blocker**. Priorities: **6a → 6b → 6d**.

Phases 0–4 are shipped (live Mac gate 2026-12-02). Phase 5 stays after-adoption backlog. Phase 6 is local UX on the existing deterministic core.

## Goals

1. **Severity** — every activity/decision event classified `harmless` | `medium` | `high` | `severe` (Python, deterministic, **no ML/LLM**).
2. **`scope watch`** — live terminal UI: colour by severity, filters, summary, and a small pixel/ASCII knight that idles and raises its shield on deny.
3. **macOS menu bar app** — SwiftUI `MenuBarExtra` with an **animated pixel knight** icon + popover feed; built/signed only on Beqa’s Mac.
4. **Pixel-art asset pipeline** — sprite sizes, frames, palettes, formats; art may need Beqa’s input.

## Non-goals

- Cloud sync, accounts, default network listeners
- LLM “explain this alert”
- Silent weakening of agent configs from the UI
- Linux/Windows native tray in this phase (`scope watch` is the cross-platform face)
- Homelab Swift/Xcode builds (impossible on the lab)

## Constraints

| Where | Allowed |
| --- | --- |
| Homelab | Docs + later Python unit/snapshot tests; **no** tsc / full suite / Docker / `npm ci` / Swift |
| Beqa’s Mac | Xcode / `swift build`, XCTest, signing/notarization, live agent checks, art review |

---

## Part 1 — Severity levels (core)

### Levels

| Level | Intent | Colour cue (UI) |
| --- | --- | --- |
| `harmless` | Safe allow / benign lifecycle | muted / soft green |
| `medium` | Common policy deny (outside write, wrap gate, fail-closed) | amber |
| `high` | Protected / sensitive path or credential-shaped access | orange–red |
| `severe` | Destructive, obfuscated exec, exfil-shaped, or burst of highs | alarm red |

### Mapping from existing rule ids (v1)

Base severity by `rule_id` when the outcome is deny/refuse/block. Allows can force `harmless` (see overrides).

| `rule_id` | Base | Typical outcome |
| --- | --- | --- |
| `default.allow` | `harmless` | allow / passthrough |
| `shell.require_scope_run` | `medium` | deny until wrapped |
| `fs.write_outside_workspace` | `medium` | deny |
| `shell.write_outside_workspace` | `medium` | deny |
| `fs.login_rc_readonly` | `medium` | deny |
| `hook.apply_patch_unparseable` | `medium` | deny |
| `hook.fail_closed` | `medium` | deny |
| `hook.unknown_event` | `medium` | deny |
| `workspace.unsafe` (D027) | `medium` | refuse |
| `fs.env_outside_workspace` | `high` | deny |
| `fs.protected` | `high` | deny (`~/.ssh`, keychains, cloud creds, …) |
| `shell.sensitive_path` | `high` | deny |
| `shell.sensitive_marker` | `high` | deny |
| `os.sandbox_deny` | `high` | OS wrap blocked |
| `net.default_deny` | `high` | deny when network policy applies |
| `shell.destructive` | `severe` | deny |
| `shell.obfuscated_exec` | `severe` | deny |

**Decision overrides**

- `permission`/`effect` allow (or empty passthrough allow) **and** in-workspace / non-sensitive → **`harmless`**.
- deny + protected/sensitive target → at least **`high`**.
- deny + outside-workspace write only → **`medium`**.

**Severe upgrades (still deterministic)**

1. Base already `severe`.
2. **Exfil shape:** sensitive/protected context **and** command matches pipe/redirect to `curl|wget|nc|ncat|ssh` **or** `base64` of key-like paths (fixed regex table in code; unit-tested).
3. **Burst:** ≥ **5** `high+` events for the same `adapter` in **10 minutes** → new event tagged `severe` with `severity_reason=burst_high` (do not rewrite old lines).

### Where severity lives

- **Write path:** `ActivityRecorder.emit` (or a single helper called before write) adds:
  - `severity`: `harmless|medium|high|severe`
  - `severity_reason`: short stable token (e.g. `rule:shell.sensitive_path`, `burst_high`)
  - `severity_version`: `1`
- **Read path:** `severity_for_event(event)` — if fields missing (old JSONL), **derive on read** with the same function. No log rewrite migration required.
- **Schema:** additive only; existing fields unchanged.

### Config overrides

Optional `~/.scope/severity.toml` (or section in future config):

```toml
[rules]
# bump or drop known rule ids
"shell.require_scope_run" = "harmless"   # example: quieter wrap noise

[burst]
count = 5
window_minutes = 10
```

Unknown rule ids → default `medium` on deny, `harmless` on allow. Overrides cannot invent new level names.

### Tests (when implementation starts — not this docs run)

- Table cases per rule id × allow/deny
- Override file honouring
- Legacy line without `severity` derives correctly
- Burst window edge cases
- Redaction unchanged

### Local read API (for watch + menu bar)

**Recommend:** read-only **JSONL tail** + `scope activity --json --follow` (and shared Python helpers). **No network listener by default.**

| Option | Verdict |
| --- | --- |
| Follow `~/.scope/logs/activity.jsonl` / CLI `--follow` | **v1 pick** — local, simple, testable |
| Unix socket under `~/.scope/` | Later if follow cost hurts battery |
| localhost HTTP | Reject for ethos |

Also expose `scope activity --summary --window 30` for header/icon state (worst + counts + per-adapter).

Doctor/status signals (`codex_hook_trust` INACTIVE, etc.) feed the menu bar **inactive/untrusted** knight state without going through severity alone.

---

## Part 2 — `scope watch` (terminal)

### Library

**Textual** as optional extra (`scope[watch]` → `textual`). Core install stays typer/rich (no pydantic/yaml — D052).

Why Textual: header + list + detail panes, keybindings, room for a sprite widget. Rich-only is too weak for a lasting “app” layout.

### Behaviour

- Live-tail activity (same follow helper as Part 1)
- Rows colour-coded by severity
- Filters: agent (`cursor` / `claude_code` / `codex`), severity floor, rule id substring
- Summary header: worst level, counts, per-agent active/inactive glyph
- Detail pane: rule, redacted command/path, adapter, `severity_reason`
- **Knight sprite (terminal):** small pixel/ASCII (or braille/half-block) animation
  - **Idle:** gentle bob / breathing
  - **Deny (medium+):** shield raise (2–4 frames), then return to idle
  - **Severe:** brief alarm flash on sprite + row emphasis
- Keyboard: `j/k` or arrows, `f` filter cycle, `a` adapter, `s` severity floor, `Enter` detail, `q` quit, `?` help

Keep motion **tight** — playful, not noisy.

---

## Part 3 — macOS menu bar app

### Stack

- SwiftUI **`MenuBarExtra`** (macOS **14+**)
- Reads Scope via **read-only local interface**: prefer spawning/following `scope activity --json --follow` and reading doctor/status JSON (or tailing `activity.jsonl` + `~/.scope` state files). **No network.**
- **Built and signed only on Beqa’s Mac**; homelab never compiles Swift.

### Knight icon states (animated pixel art)

| State | Animation | When |
| --- | --- | --- |
| `idle` | Calm breathing loop | Protection OK; no recent high/severe |
| `allow` | Soft nod / lower shield | Recent harmless allow (short, non-spammy) |
| `block` | Shield raise | Deny at medium/high |
| `severity flash` | Palette flash by level | On event; **severe** = alarm loop (short, then settle) |
| `inactive` | Dim / “asleep” knight, cracked or lowered shield | Doctor/status: Codex untrusted INACTIVE, adapter not installed, Scope off |

Template menu-bar rendering: use template-friendly assets where possible; severity flashes may use non-template colour overlays.

### Popover

- Recent events grouped by severity (severe → high → medium; collapse harmless)
- Per-agent status: Cursor / Claude / Codex hooks active or not (and Codex trust INACTIVE)
- Quick actions:
  - Open `scope watch` (Terminal/`open` helper)
  - Pause notifications (local pref)
  - Open logs (`~/.scope/logs/`)
- Notifications: **high/severe only**, rate-limited (e.g. 1 / 2 min / adapter); respect Focus

Optional later (not required for MVP): allow-once via CLI — out of critical path for first menu-bar ship if it delays art/icon polish.

### Build / sign

| Stage | What |
| --- | --- |
| Dev | SwiftPM under `macos/ScopeBar/` + `macos/build.sh` on Beqa’s Mac |
| Dist | Developer ID sign + notarize `.app` |
| Brew | Homebrew cask after notarization |
| Login item | Opt-in `SMAppService` |

CLI discovery: `SCOPE_CLI` → login-shell `which scope` → `~/.scope/runtime/...`. Missing CLI → `inactive` + install hint.

---

## Part 4 — Pixel-art asset plan

Art is a **hard dependency** that may need **Beqa’s hand** (or a commissioned pass). Engineers can placeholder with geometric pixels; shipping identity needs final sprites.

### Sizes

| Surface | Logical size | Export |
| --- | --- | --- |
| Menu bar | 18–22 pt | `@1x` + `@2x` (e.g. 22×22 and 44×44), template variants |
| Popover hero | 64×64 or 96×96 | `@2x` |
| README / site | 128×128 (and GIF) | full colour |
| Terminal watch | 8×8 to 16×16 tile, or ASCII fallback derived from same silhouette | Unicode/half-block frames in repo |

### Animations (frame counts — proposed)

| Anim | Frames | FPS (approx) | Notes |
| --- | --- | --- | --- |
| Idle breathe | 4–6 | 4–6 | loop |
| Allow nod | 3–4 | 8 | one-shot |
| Block shield-raise | 4–6 | 10 | one-shot |
| Severe alarm | 4–8 | 12 | short loop then stop |
| Inactive | 2 (static + dim) | — | |

### Palette per severity

Keep a **small shared palette** (≤16 colours) for OSS charm:

| Level | Accent |
| --- | --- |
| harmless | soft mint / steel |
| medium | amber |
| high | vermillion |
| severe | hot red + brief white flash |
| inactive | desaturated slate |

Knight + shield silhouette constant; only cape/shield glow and flash layer change.

### Formats & source

| Format | Role |
| --- | --- |
| **Aseprite** (`.aseprite`) | Source of truth (layers: body, shield, fx) |
| PNG sprite sheets | Runtime (menu bar / popover); one sheet per anim or packed atlas |
| GIF / APNG | README demo |
| Optional JSON frame map | `{idle: {frames, duration_ms}, ...}` next to sheets |

Repo layout (planned): `assets/knight/` (source + exports), `apps/ScopeMenuBar/Resources/Knight/`, `src/scope/watch/sprites/` (terminal frames).

### Who makes the art

1. Beqa sketches / Aseprite pass (preferred for identity), **or**
2. Placeholder pixels in 6c → Beqa replaces before 6e launch  
Document credit in README. No generative-AI “brand mascot” as final without Beqa OK.

### README demo GIF

- 8–12 s: idle knight → medium deny (shield up) → high flash → back to idle  
- Capture: `scope watch` **or** menu bar screen recording on Mac  
- Store: `docs/images/scope-knight-demo.gif` (or `assets/knight/demo.gif`)

---

## Sub-phases (review stop at each boundary)

| ID | Scope | Acceptance | Verification |
| --- | --- | --- | --- |
| **6a Severity** | Classifier, schema fields, derive-on-read, config overrides, `activity --follow/--summary/--severity` | All current rule ids mapped; old JSONL works; overrides tested | Targeted pytest on lab |
| **6b `scope watch`** | Textual UI, filters, header, ASCII/pixel knight idle + shield on deny | Usable on fake HOME feed; keys documented | Snapshot/logic tests + Mac eyeball |
| **6c Assets** | Aseprite source + PNG sheets + palettes + frame map; placeholder OK if labeled | Sizes/frames match table; README shows stills | Visual checklist on Mac; no Swift required |
| **6d Menu bar** | MenuBarExtra, animated icon states incl. inactive/INACTIVE, popover feed + agent status, high/severe notifications, local read-only data path | Manual checklist green on Beqa’s Mac | XCTest + VERIFICATION_LOG checklist |
| **6e Polish / launch** | Motion timing, demo GIF, signing plan, brew cask notes, docs | Feels playful not hectic; signed build path clear | Mac review gate |

**Process:** implement sub-phase → targeted tests where applicable → push `main` → **STOP for Beqa** → only then start the next.

---

## Module map (planned)

```
src/scope/activity/severity.py
src/scope/activity/follow.py
src/scope/activity/summary.py
src/scope/watch/          # Textual (extra)
assets/knight/            # Aseprite + PNG + GIF
apps/ScopeMenuBar/        # SwiftUI (Mac only)
docs/PHASE6_PLAN.md
docs/VERIFICATION_LOG.md  # Mac UX checklist entries
```

---

## Open questions for Beqa

1. **Art ownership:** Will you draw the knight in Aseprite, or should we ship labeled placeholders until you (or a pixel artist) delivers finals?
2. **Menu bar min OS:** Confirm **macOS 14+**?
3. **Burst defaults:** OK with **5 highs / 10 minutes**, or quieter/louder?
4. **Wrap noise:** Should `shell.require_scope_run` default to `medium` or override-able down to `harmless` for daily wrap users?
5. **Terminal sprite:** Prefer true pixel blocks, braille art, or a one-line ASCII knight if the terminal font is hostile?
6. **Notifications:** High+severe only — should **severe** also play a short sound, or silent banners only?
7. **Inactive art:** Dim knight vs “sleeping” vs “broken shield” for Codex INACTIVE / Scope off?
8. **Allow-once in menu bar:** Needed in 6d MVP, or defer to post-6e so art + icon polish land first?
9. **Name of the mascot:** “Scope Knight”, “Squire”, or unnamed guardian?

### Recommended picks (if you want defaults)

| Q | Rec |
| --- | --- |
| Art | Placeholders in 6c; Beqa finals before 6e |
| OS | macOS 14+ |
| Burst | 5 / 10m |
| Wrap rule | `medium` + config override |
| Terminal | Half-block pixel first, ASCII fallback |
| Sound | Off by default; banner only |
| Inactive | Dim + lowered shield |
| Allow-once | Defer past 6d MVP |
| Name | Unnamed “guardian knight” until you pick |

---

## Decisions (when plan approved)

| ID | Topic |
| --- | --- |
| D036 | Phase 6 UX = severity + watch + pixel knight menu bar (no fintech chrome) |
| D037 | Severity schema + derive-on-read; no LLM |
| D038 | Local follow/JSONL read-only API; no default network listener |
| D039 | Easy Mac install: Scope Guard / `scope-guard`, `homebrew-tap`, `scope init`, install.sh |
| D040 | Pixel knight is the product mascot; assets versioned under `assets/knight/` |
| D041 | PyPI Trusted Publishing (OIDC): rc→TestPyPI, final→PyPI; no API tokens |
| D042 | `scope watch` Textual TUI; optional `[watch]`; knight module swappable for 6c |
| D043 | macOS ScopeBar SwiftPM MenuBarExtra; build on Beqa’s Mac only |
| — | Swift menu bar only on Beqa’s Mac (see D036 / D043) |

## Exit (this planning delivery)

- [x] `docs/PHASE6_PLAN.md` rewritten for pixel-knight direction  
- [x] `docs/ROADMAP.md` Phase 6 section with unchecked sub-phases + review gate  
- [x] Commit + push `main`  
- [ ] **STOP — Beqa review** (no implementation)  
