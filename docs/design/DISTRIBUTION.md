# Distribution & bundling (plan)

**Status:** plan approved (Beqa). D047–D049 shipping; Homebrew packaging lives in `packaging/homebrew/` (local tap smoke only — **no public tap push**).  
**Goal:** non-technical users get a working CLI + ScopeBar with the fewest commands.  
**Current baseline:** PyPI name `scope-guard`, CLI `scope`, packaging under `packaging/homebrew/`, notarized `ScopeBar` via `macos/release.sh`, PyPI Trusted Publishing on tag (`release.yml`), tap `BeqaKs/homebrew-tap` (private until launch).

---

## Target experience (macOS)

| Step | What the user does | What happens |
| --- | --- | --- |
| Install | `brew install --cask beqaks/tap/scope-bar` | CLI (with **watch/Textual included by default**) **and** `ScopeBar.app` |
| First run | `scope init` | Detect agents → install hooks → offer launch ScopeBar + login item → `scope verify` → redesigned success screen with **one** next step |
| Remove | `scope uninstall` | Hooks + login item + app removed; backups restored |
| Update | `brew upgrade` | Formula + cask both bump; ScopeBar shows **Update available** if CLI and app versions differ |

---

## 1. Brew shape — how one install gets CLI + app

### Options

| | Shape | User command | Pros | Cons |
| --- | --- | --- | --- | --- |
| **A** | Formula depends on cask | `brew install beqaks/tap/scope-guard` | Matches the already-documented install line; formula owns the Python CLI (brew-native); cask owns `.app` | Formula→cask depends are less common than the reverse; CLI-only Mac needs an escape hatch |
| **B** | Cask depends on formula | `brew install --cask beqaks/tap/scope-guard` (or bare install if only a cask exists) | Idiomatic Homebrew for GUI + CLI | Changes the happy-path command (`--cask` or rename); easy to install the wrong token |
| **C** | Formula only + `scope bar install` | `brew install …` then `scope bar install` | Simple formula; no cask yet | **Two commands** — loses for non-technical users; updates for the app are not `brew upgrade` |

### Decision: **B′ (cask `scope-bar` depends on formula `scope-guard`)** — implemented in `packaging/homebrew/` (D050)

Homebrew formulae **cannot** `depends_on cask:` (no formula→cask edge in current Brew). Option **A** is therefore blocked.

| Public command | What installs |
| --- | --- |
| **`brew install --cask beqaks/tap/scope-bar`** | Formula `scope-guard` (CLI + `[watch]` resources) **then** notarized `ScopeBar.app` |
| `brew install beqaks/tap/scope-guard` | CLI only; caveats print the cask line |

- **Formula `scope-guard`:** `Language::Python::Virtualenv` + locked `resource` blocks for `scope-guard[watch]` deps; `bin/scope` symlink.
- **Cask `scope-bar`:** `depends_on formula: "scope-guard"`; zip from GitHub Releases (`ScopeBar-<version>.zip`).
- Sources of truth in-repo: `packaging/homebrew/Formula/scope-guard.rb`, `packaging/homebrew/Casks/scope-bar.rb` (copy into `BeqaKs/homebrew-tap` at publish time).
- Reject **C** for the default path. Keep `scope bar …` only as recovery/doctor helper.
- Local smoke: `bash packaging/homebrew/test-local.sh` (throwaway tap `beqaks/scope-local`, isolated `--appdir`).

---

## 2. `scope init` (no flags)

Extend today’s detect → setup → doctor flow:

1. Detect Cursor / Claude Code / Codex; confirm which to protect (defaults: found agents).
2. Install hooks / backups / runtime (existing).
3. **macOS only:** if ScopeBar is present (brew cask / known paths), prompt:
   - Launch ScopeBar now? (default yes)
   - Start at login? → prefer **`SMAppService`** (already in `LaunchAtLogin.swift`, macOS 13+); LaunchAgent plist only as fallback for older/odd installs.
4. Run **`scope verify`** (friendly summary; full matrix stays behind verbose/doctor).
5. End on the redesigned **ON GUARD** success screen with **one** next step (e.g. “Open Cursor and keep coding” or Codex `/hooks` trust if needed — pick the single highest-priority tip).

Non-interactive: `scope init -y` answers yes to launch/login on macOS when the app exists; skips GUI prompts on Linux/Windows.

**Review stop:** Beqa signs off prompt copy + which single “next step” wins when several apply.

---

## 3. `scope uninstall`

One command should reverse install for non-technical users:

1. Restore adapter backups (today’s `--adapter all` behavior; make **all** the default when no adapter flag).
2. Unregister login item (`SMAppService` unregister / LaunchAgent remove).
3. Quit ScopeBar if running; remove the app when we installed it (brew cask uninstall via `brew uninstall --cask scope-bar` when brew-managed; never `rm -rf` a random `/Applications` copy the user made).
4. Leave a one-line note: `brew uninstall scope-guard` removes the CLI (and pulls the cask if linked).

`scope uninstall` does **not** run `brew uninstall` itself (permission / surprise). It prints the brew line when the install looks brew-managed.

**Review stop:** Confirm default adapter = all, and whether uninstall should refuse to delete a non-brew `.app`.

---

## 4. Updates

- **Source of truth for upgrades:** `brew upgrade` (formula + dependent cask).
- **ScopeBar hint:** compare app `CFBundleShortVersionString` to `scope version`. If they differ → popover/footer **Update available — run `brew upgrade`**. Do not auto-download outside brew for v1.
- PyPI/uv/pipx users: no auto app; bar discovery may still find a leftover `.app` — hint only if both exist and versions diverge.

---

## Open questions

### Q1 — Code signing & notarization (**approved — account exists**; **D049 scripted**)

Beqa **has** an Apple Developer account. Public ScopeBar builds use **Developer ID Application** + notarization. Local `macos/build.sh` stays **ad-hoc** for day-to-day Mac work; **`macos/release.sh`** produces the notarized cask zip.

| Step | Detail |
| --- | --- |
| Certificate | **Developer ID Application** (not Mac App Distribution / App Store) |
| Hardened runtime | `codesign … --options runtime` + `--timestamp` |
| Entitlements | `macos/ScopeBar.entitlements` — empty dict today; add `com.apple.security.*` only if proven necessary |
| Sign order | Inside-out: nested frameworks/dylibs → `Contents/MacOS/ScopeBar` → `.app` (**no `--deep`**) |
| Notary | `ditto -c -k --keepParent` → `xcrun notarytool submit … --wait` → `stapler staple` → re-zip stapled app |
| Keychain profile | Stored once on the Mac (`notarytool store-credentials`) — **credentials never in the repo / never printed by scripts** |
| Cask artifact | `macos/dist/ScopeBar-<version>.zip` + printed `sha256` (do not commit the zip) |
| Cask policy | Leave Homebrew `quarantine` on (default) |

**Release command (Beqa’s Mac):**

```bash
export SCOPE_SIGN_IDENTITY='Developer ID Application: …'
# notarize only:
export SCOPE_NOTARY_PROFILE='…'   # local keychain profile name; do not commit
bash macos/release.sh --notarize
```

| Env var | Required | Purpose |
| --- | --- | --- |
| `SCOPE_SIGN_IDENTITY` | yes (sign) | codesign Developer ID Application identity (login keychain) |
| `SCOPE_NOTARY_PROFILE` | yes (`--notarize`) | `notarytool` keychain profile name — keep local; never commit |
| `SCOPE_BAR_DIST` | no (default `macos/dist`) | output directory for `.app` / zip |
| `SCOPE_NOTARY_SUBMISSION` | no | Resume: wait/staple an existing notary submission id (skips build/sign/submit) |
| `SCOPE_SKIP_BUILD` | no (`0`) | If `1`, re-sign the existing `dist/ScopeBar.app` without rebuilding |

Apple Team IDs and keychain profile names stay on the signing Mac / in local
env — not in this repository.

Verify after `release.sh`: `codesign --verify --deep --strict --verbose=2`, `spctl -a -vvv -t exec` (expect **accepted**, source **Notarized Developer ID**), `xcrun stapler validate`.

**CI secrets list (for a later macOS job — do not add yet):**

| Secret | Purpose |
| --- | --- |
| `APPLE_DEVELOPER_ID_CERT_P12` (base64) | Developer ID Application cert |
| `APPLE_DEVELOPER_ID_CERT_PASSWORD` | P12 password |
| `APPLE_API_KEY_P8` / `APPLE_API_KEY_ID` / `APPLE_API_ISSUER_ID` | App Store Connect API key for `notarytool` (preferred over Apple ID password in CI) |
| `APPLE_TEAM_ID` | Team ID |
| Tap write token (optional) | Bump `BeqaKs/homebrew-tap` after release |

Gatekeeper without notarization: “cannot be opened” / right-click Open; quarantine xattr sticks on download. Do not disable cask quarantine to paper over unsigned builds.

### Q2 — CLI ↔ app discovery

Today: app probes `SCOPE_CLI`, `~/.local/bin/scope`, `~/.scope/runtime/bin/scope`, Homebrew bins, `PATH` (`ScopeCLI.swift`). CLI does not yet locate the app.

| Option | Approach |
| --- | --- |
| **A — Path conventions only** | Document brew prefixes + `~/Applications` / `/Applications` |
| **B — Stamp file** | `scope init` / brew `post_install` writes `~/.scope/install.json` (`cli`, `app`, `version`, `method`) |
| **C — Env only** | `SCOPE_CLI` / `SCOPE_BAR_APP` |

**Recommendation: B (+ keep A as fallback).** Stamp is durable across PATH differences (uv vs brew). App reads stamp first, then today’s candidate list. CLI uses stamp for `scope bar launch` / init prompts. Never point hooks at Cellar Python (D026/D044 unchanged).

---

### Q3 — Python packaging for brew

| Option | Notes |
| --- | --- |
| **Virtualenv formula + resources** | Current stub; after PyPI, generate resources (`homebrew-pypi-poet` / pip resource blocks); `pip install scope-guard[watch]` into `libexec` |
| **Depend on uv / pipx** | Non-deterministic, fights `brew audit`, network at runtime |
| **Bottle a standalone binary** | PyInstaller/etc. — heavy, separate Mac CI story |

**Recommendation: virtualenv formula + PyPI resources; bake `[watch]` into the default install.** No uv/pipx dependency inside the formula. `brew audit` expects locked resource sha256s once we’re off the GitHub tarball URL.

---

### Q4 — Windows & Linux (PyPI)

- **`pipx install scope-guard`** / **`uv tool install scope-guard`** (and `scripts/install.sh` fallback): **CLI only** (includes Textual watch).
- No ScopeBar build.
- **`scope init`:** same agent/hook/verify flow; on non-macOS print one clear line: menu bar is macOS-only — use **`scope watch`** for live protection view. Do not error.
- Uninstall: hooks + backups only (no login item / app).

---

### Q5 — Versioning

| Option | Notes |
| --- | --- |
| **Single version** | `pyproject.toml` `project.version` is canonical (today `1.0.0rc4`); CLI via package metadata |
| **Independent app semver** | Diverges fast; “update available” becomes noise |

**Recommendation: one shared version.** Release tag `vX.Y.Z` = PyPI = formula = cask app version. Generate `CFBundleShortVersionString` / `CFBundleVersion` in `macos/build.sh` from `pyproject.toml` (stop hand-editing Info.plist `1.0.0`). Swift source has no second constant.

---

### Q6 — CI release pipeline (outline only — do not implement here)

1. **Tag `v*`** (Beqa-only): existing Linux job builds sdist/wheel → TestPyPI (`rc`) or PyPI.
2. **New `macos-13`/`macos-14` job** (needs Apple secrets):
   - `macos/build.sh release`
   - `codesign` with Developer ID (cert + key in CI secrets / App Store Connect API key)
   - `notarytool submit` + staple
   - Zip `ScopeBar.app` → attach to GitHub Release for that tag
3. **Tap bump job or script:** update formula `url`/`sha256` (or PyPI resources) + cask version/`url`/`sha256` in `BeqaKs/homebrew-tap`; open PR or push (human gate on first public release).
4. **Secrets Beqa must create:** Apple Team ID, Developer ID cert, notary API key, tap write access. Agents never publish the tap or create tags.

---

## Implementation phases (review after each)

| Phase | Work | Where |
| --- | --- | --- |
| **D0 — Decisions** | Brew shape A; Apple account exists; uninstall defaults | **Done** |
| **D1 — Formula + watch default** | Virtualenv formula installs `[watch]`; resource blocks; caveats; INSTALL.md | **`packaging/homebrew/`** (D050); local Mac smoke via `test-local.sh` |
| **D2 — Cask + discovery stamp** | Cask `scope-bar` → formula; notarized zip sha; `install.json` | Cask + local file:// smoke **Mac** (D050); stamp already D047 |
| **D3 — Init / uninstall UX** | Prompts, verify, one next step, uninstall login + brew hints, `install.json` | **CLI done (Linux)**; live SMAppService **Mac review** |
| **D4 — ScopeBar version + update hint** | Plist from `pyproject.toml`; version compare UI; argv/URL login-item contract + single-instance forward | Swift **Mac** (D048) |
| **D5 — Signing & notarization** | Developer ID, notarytool, staple; replace ad-hoc for release artifacts | **Mac** via `macos/release.sh` (D049) |
| **D6 — CI outline → implement** | macOS GHA job, release asset, tap bump script | Implement when D0–D5 approved; secrets on Mac/Apple side |
| **D7 — PyPI Linux/Windows copy** | Init messaging for no menu bar; INSTALL.md cross-platform | **Linux OK** |

Ship order: **D0 → D1 → D2 → D3 → D4**; **D5** can start as soon as the Apple account exists (parallel to D3); **D6** after D5; **D7** anytime after D3.

---

## Out of scope for this plan

- Creating tags, GitHub Releases, or pushing `homebrew-tap`
- Publishing to PyPI / TestPyPI
- Implementing the macOS CI job or buying the Apple membership
- Windows/Linux native tray apps

---

## Decisions (resolved / remaining)

1. **Brew shape:** **B′** — cask `scope-bar` depends on formula `scope-guard` (formula→cask unsupported); public line `brew install --cask beqaks/tap/scope-bar`.
2. **Apple Developer:** **enrolled** — signing/notarization in scope (Mac phase).
3. **Uninstall defaults:** adapter **`all`**; never delete non-brew `.app`s; print brew uninstall lines only.
4. **Init next-step priority:** Codex `/hooks` trust → verify failure → `scope watch` (non-macOS) → “keep coding”.

---

## CLI → ScopeBar contract (Swift must implement)

The Python CLI never links against AppKit. It drives the app with macOS `open`:

| Action | Command |
| --- | --- |
| Launch + register login item | `open -na /path/to/ScopeBar.app --args --register-login-item` |
| Launch only | `open -na /path/to/ScopeBar.app` |
| Unregister login + quit | `open -na /path/to/ScopeBar.app --args --unregister-login-item --quit` |

**Argv flags** (order-independent; ignore unknowns):

| Flag | Required behavior |
| --- | --- |
| `--register-login-item` | `SMAppService.mainApp.register()` (macOS 13+); then run normally as menu bar app |
| `--unregister-login-item` | `SMAppService.mainApp.unregister()` |
| `--quit` | Terminate after handling other flags (used with unregister on uninstall) |

**Optional URL scheme** (same semantics; implement when convenient):

- `scopebar://register-login-item`
- `scopebar://unregister-login-item`

**Discovery (CLI):** `~/.scope/install.json` → `SCOPE_BAR_APP` → Homebrew Caskroom → `/Applications` / `~/Applications` (`ScopeBar.app`).  
**Discovery (app → CLI):** keep today’s `ScopeCLI.swift` list; prefer `install.json` `cli` when present.

**`~/.scope/install.json` shape:**

```json
{
  "version": "1.0.0rc4",
  "method": "brew",
  "cli": "/opt/homebrew/bin/scope",
  "app": "/Applications/ScopeBar.app",
  "updated_at": "2026-12-02T15:00:00Z"
}
```

`method` is one of `brew` | `pipx` | `uv` | `venv` | `unknown`. Written by `scope init` (and later brew `post_install` if useful).
