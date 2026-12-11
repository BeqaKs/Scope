# Scope CLI redesign (design review)

**Status:** implemented in `src/scope/ui` (D046). Real renders: `docs/design/cli/real/`.  
**Reference:** ScopeBar at `ceb5706` (`macos/ScopeBar`: Theme, HeroCard, Humanizer, Sections).  
**Mocks:** `docs/design/cli_mock.py` → `docs/design/cli/*.svg` (+ PNG).

## Iteration notes (post-ef58c62 review)

Chromium was blanking the knight because half-blocks without `bgcolor` emitted almost no SVG nodes.
Mocks now paint every cell as `▀` with `Style(color=…, bgcolor=…)` (transparent = terminal `#1C1C1F`).
PNGs are **Playwright Chromium screenshots at 2×**, not cairosvg.

Status default (100 cols): hero (knight + reticle + headline + pill + speech) → severity tiles → agent pills → last 3 events.
Degrade sample: `status_*_80.svg`.

Activity: severity mapping matches bar risk (destructive=SEVERE, protected read=HIGH, outside write=MEDIUM); `[HIGH]`-style badges; Today/Yesterday; filter footer.

Doctor: Agents / Protection / Runtime plain language; raw ids only via `--verbose` tip; all three agents shown.

Init: hero + ✓ checklist + `scope status` / `scope watch`. Error: three lines, no Typer box.


Beqa: the CLI “looks horrible” next to ScopeBar. Bar is bold and modern; CLI must match that language without AI-slop (no emoji spam, no purple glow, no loose cards). Aligned grid, restrained color, real data.

---

## 1. Audit — what looks bad today (fake HOME)

Ran every user-facing surface under an isolated `$HOME` (`.venv/bin/scope`, 2026-12-02). Raw captures: `docs/design/cli/before_*.txt`.

| Command | What it looks like now | What’s wrong next to ScopeBar |
| --- | --- | --- |
| `scope --help` / `scope <cmd> --help` | Default Typer / Rich help boxes | Fine as machinery; brand is absent (no SCOPE wordmark, no tone). Acceptable to leave mostly stock; optionally tint title line later. |
| `scope --version` / `scope version` | Bare `1.0.0rc4` | OK — keep minimal. |
| `scope status` | Path dump + giant ASCII capability matrix (`Agent` / `Hook` / `OS` × every row) with long `detail:` wraps | Reads as a debug dump, not a status product. No hero state, no agent pills, no severity. Coverage labels (`configured-unverified`, `advisory`…) dominate the viewport. |
| `scope status` (empty install) | Same wall; “Installed adapters: (none)” buried under paths | Should lead with **SHIELD DOWN** / fix note, not a 40-line matrix. |
| `scope doctor` | Fixed-width `Check / Label / Detail` text table, 100-char rule | Honest but drab; labels are engineer jargon; no agent summary; no single “healthy / exposed” headline. |
| `scope activity` / `log` | Pipe-joined JSONL fields + machine footer `# events=…` | Raw schema, not human titles. No severity color, no ×N collapse, no relative time, no agent column. |
| `scope setup` | Key/value echoes + five “Note:” lines + decision ids (D015/D017) | Feels like a changelog dump. Success should feel like **ON GUARD**, then a short installed summary + next commands. |
| `scope init` | Plain “Detected agents:” list + Y/n prompts; then doctor text dump | No celebration / brand moment on success; prompts are OK (TTY). |
| `scope uninstall` | One-liner + “Restored:” paths | Acceptable; light polish (section label + paths) later. |
| `scope profiles` / `profile` | Plain paragraphs | Fine; out of hero scope. |
| Errors (`nosuch`, bad flags) | Default Typer red panel | Usable; restyle to square SCOPE error panel + command chip (see mock). |
| `--json` outputs | Structured JSON | **Must stay byte-stable for ScopeBar** — out of visual redesign. |

**Keep as-is for this redesign:** `watch` (Textual TUI — separate surface), `run` / `verify` / `report` (operator tools; can inherit tables later), non-TTY / `NO_COLOR` / `--json`.

---

## 2. Visual language (Rich)

### Principles

1. **One composition per command** — status/init open with a hero; doctor/activity open with a sectioned dashboard. Not a spreadsheet first.
2. **Brand first** — `SCOPE` wordmark on hero panels (status / init). Headlines never overpower the brand mark.
3. **Meaning color only** — green / amber / orange / red / grey. No decorative purple, no glow, no emoji.
4. **Aligned grid** — fixed columns for agent · time · state; section rules use ` LABEL ────`.
5. **Real data** — humanizer phrases, relative times, collapsed repeats, doctor facts. No filler badges.
6. **Degrade cleanly** — `NO_COLOR`, non-TTY, and `--json` keep today’s plain / JSON contracts.

### Palette (from ScopeBar `Theme.swift`)

| Token | RGB | Use |
| --- | --- | --- |
| Background | `28,28,31` | SVG theme / mental model (terminal bg is user’s) |
| Card | `36,36,40` | Hero / error panel fill hint |
| Hairline | `48,48,54` | Rules, quiet borders |
| Text primary | `235,235,235` | Headlines, titles |
| Text secondary | `158,158,168` | Speech, details |
| Text tertiary | `107,107,117` | Section labels, footers |
| OK | `89,199,120` | ON GUARD, ok dots |
| Warn | `230,173,51` | inactive agent, warn state |
| Danger | `235,84,74` | SHIELD DOWN, fail, errors |
| Harmless | `158,158,158` | severity |
| Medium | `232,178,51` | severity |
| High | `242,128,46` | severity |
| Severe | `237,77,69` | severity |

### State headlines (match HeroCard)

| State | Headline | Capsule example |
| --- | --- | --- |
| Protected | `ON GUARD` | `Protected · N of M agents` |
| Inactive / gap | `SHIELD DOWN` | `Exposed · N of M agents` |
| Unknown / CLI missing | `CAN'T SEE` | `Status unknown` |
| Fresh high+ block | `HOLD THE LINE!` | `{Severity} · blocked just now` |

### Agent pills

Horizontal: `● Cursor  ● Claude Code  ● Codex`  
Dot: ok=green, inactive=amber, failed=red, missing/unknown=grey.  
Fix notes under the row (ScopeBar `EventHumanizer.fixNote`), with `scope …` / `/hooks` chips bold.

### Activity rows

Port Swift humanizer table (`rulePhrases` / lifecycle titles):

- Title e.g. `Blocked write outside workspace`
- Severity dot (palette above)
- Collapsed repeats inline `×N`
- Agent display name, relative time (`just now` / `2m ago` / `1h ago` / `1d ago`)
- Detail line: abbreviated path or command

### Pixel knight banner

- **Where:** `scope status` and successful `scope init` / `setup` hero only (not doctor, not every error).
- **How:** half-block ANSI (`█▀▄`) from ScopeBar’s 16×16 `PixelKnight` grid + corner reticle ticks. **No braille**, no emoji.
- **Poses:** rest (protected), down (shield down), unsure (can’t see), shield-up optional for HOLD THE LINE.
- **Off:** when `NO_COLOR`, non-TTY, or width &lt; ~72 — print headline + capsule only.

### Components (Rich)

| Piece | Rich primitive |
| --- | --- |
| Hero | `Panel` + `Table.grid` (art \| copy), `box.SQUARE` |
| Section label | `Text` + hairline dashes |
| Agent row | `Text` with colored `●` |
| Severity 24h | 4-column `Table` (count + colored name) |
| Doctor / checks | `Table` with `box.SIMPLE_HEAD`, short states `ok|warn|skip|fail` |
| Activity | headerless `Table` (dot, title, agent, when) |
| Error | square `Panel`, danger border, command chip |
| Commands in prose | bold primary on `scope …` tokens |

### Coverage labels → short states

Doctor (and status detail drill-down) map engineer labels for display:

| Internal | Display | Color |
| --- | --- | --- |
| enforced-verified / healthy configured | `ok` | green |
| configured-unverified needing action / missing verify | `warn` | amber |
| unsupported / not installed / opt-in off | `skip` | grey |
| failed | `fail` | red |

Full capability matrix moves behind `scope status --verbose` (or `--matrix`) so default status matches the bar.

---

## 3. Per-command before → after

### `scope status`

**Before:** path preamble + 20–40 capability rows.  
**After (default):** hero (knight + headline) → agents → severity 24h → one-line footer (`version · profile · ~/.scope`).  
**After (`--verbose`):** today’s matrix (plain or lightly styled).  
**`--json`:** unchanged.

Mocks: [`cli/status_protected.svg`](cli/status_protected.svg), [`cli/status_shield_down.svg`](cli/status_shield_down.svg).

### `scope doctor`

**Before:** raw check table.  
**After:** `DOCTOR` + one-line health → agent pills → checks table with `ok|warn|skip|fail` → legend. Still reports every probe (including `hook_live`); no activity-log side effects (D045).  
**`--json`:** unchanged.

Mock: [`cli/doctor.svg`](cli/doctor.svg).

### `scope activity` / `log`

**Before:** `ts | type | evidence=… | severity=… | rule=…`.  
**After:** `WATCH LOG · 24h` + humanized collapsed rows + footer (`N rows · collapsed · raw count`). Flags (`--limit`, `--min-severity`, …) stay.  
**`--json`:** unchanged (raw events).

Mock: [`cli/activity.svg`](cli/activity.svg).

### `scope init` / `setup` (success)

**Before:** adapter/profile/backup notes + decision footnotes.  
**After:** ON GUARD hero → Installed key/values → Next command list. Keep interactive prompts on TTY; `-y` path ends on the hero. Verbose notes → `scope doctor` / docs.

Mock: [`cli/init_success.svg`](cli/init_success.svg).

### `scope uninstall`

Light sectioning: `UNINSTALLED` + restored paths. No knight.

### Errors

Square danger panel, bold bad token, `scope --help` chip.  
Mock: [`cli/error.svg`](cli/error.svg).

### Help / version

Version stays one line. Help can keep Typer layout; optional subtitle “autonomy, within boundaries.”

---

## 4. Implementation plan (next phase — still not this commit)

Ordered, testable slices. **Do not start until design is approved.**

1. **`scope/ui/theme.py`** — colors, section helper, `cmd_text`, NO_COLOR / TTY detection, `Console` factory.
2. **`scope/ui/humanize.py`** — port `EventHumanizer` + `EventCollapser` + relative time + agent names (unit tests vs Swift fixtures).
3. **`scope/ui/knight.py`** — half-block renderer + poses; width/NO_COLOR gate.
4. **`scope/ui/render_status.py`** — hero + pills + severity; wire `status` default; `--verbose` keeps matrix via existing `format_status_table`.
5. **`scope/ui/render_doctor.py`** — replace `format_doctor` pretty path only.
6. **`scope/ui/render_activity.py`** — replace `format_activity_text` pretty path; collapse adjacent rows.
7. **Init/setup/uninstall/error** — thin wrappers calling the same hero / panel helpers.
8. **Tests (fake HOME):** snapshot-ish assertions on `Console.export_text()`; JSON golden unchanged; non-TTY has no color codes; knight omitted when narrow/`NO_COLOR`.
9. **Docs:** short note in `CHANGELOG` + decision D046 when implementing.

**Non-goals for the first implementation PR:** rewriting `watch`, changing doctor check *semantics*, touching `macos/`, or altering `--json` schemas.

### Dependency

Rich is already pulled in via Typer. Prefer using it explicitly in `pyproject` when implementing (not required for this design commit).

---

## 5. How to regenerate mocks

```bash
# from repo root (cairosvg optional for PNG)
.venv/bin/python docs/design/cli_mock.py
.venv/bin/python docs/design/cli_mock.py --preview   # also print to terminal
```

Artifacts: `docs/design/cli/{status_protected,status_shield_down,doctor,activity,init_success,error}.{svg,png}`.

---

## 6. Review checklist

- [ ] Headlines match ScopeBar (`ON GUARD` / `SHIELD DOWN` / `CAN'T SEE` / `HOLD THE LINE!`)
- [ ] Severity palette matches Theme.swift
- [ ] Humanizer strings match Swift table (incl. `Blocked write outside workspace`)
- [ ] Repeats show `×N`; times relative
- [ ] Agent pills with status dots
- [ ] Knight only on status/init; half-blocks; no braille; no emoji spam
- [ ] `--json` / `NO_COLOR` / non-TTY unchanged
- [ ] Default status is not the capability matrix
