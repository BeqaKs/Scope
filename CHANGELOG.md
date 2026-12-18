# Changelog

## Unreleased

### Added
- **Stable Homebrew cuts:** `force_version=1.0.0` (exact `X.Y.Z`) publishes a
  Latest (non-prerelease) `brew-v*` release with public browser download URLs
  (`scripts/homebrew_set_public_assets.sh`); rc stays prerelease + API assets.
- **Antigravity CLI adapter:** detect `agy` / `~/.gemini/antigravity-cli`,
  install fail-closed PreToolUse into `~/.gemini/config/hooks.json` (named
  `scope-guard`), setup/rollback/uninstall, doctor + ScopeBar agent list,
  wizard multiselect. Wire is `{"decision":"deny"}` on exit 0 (same family as
  Gemini CLI). Docs: https://antigravity.google/docs/hooks/
- **Unprotected-agent warning:** known plugin-only / no-hook CLIs (OpenCode,
  OpenClaw, Amp, …) that Scope finds on disk or PATH are reported in the
  wizard and `scope doctor` as "found, NOT protected (no Scope hook support)".
- **Automatic Homebrew releases:** merges to `main` (after Test) and
  `workflow_dispatch` build/sign/notarize, publish `brew-v*` releases,
  and bump `beqaks/tap` (`docs/RELEASING.md`).

### Docs
- **Public install:** README / INSTALL / FAQ drop private-tap token steps;
  `brew install beqaks/tap/...` with honest agent caveats (Cursor unsaved
  buffers; Gemini/Antigravity experimental; Cline/Kiro/Devin/Windsurf
  unverified).
- **README (rea-style landing):** centered hero with icon, bold tagline,
  flat-square badges, ScopeBar shot + caption, then What / Get started /
  How it works / agents / blocks / presets / Also in the box / Questions /
  Documentation. Author line remains **Beqa** only.
- **README screenshots rebuilt:** `scope-activity-blocked.png` and
  `scope-init-wizard.png` are rendered from scratch via Rich SVG → PNG
  (`scripts/export_readme_screenshots.py`): real adapter denies seeded in a
  fake HOME, `$ ` prompts only, `~` paths only, window title `scope`, no
  host/user identity. Verified with tesseract OCR + byte greps.

### Fixed
- **Version tests vs brew bumps:** `test_cli_version` / `test_install_init` no
  longer pin a literal `1.0.0rcN`; they assert CLI/metadata match
  `pyproject.toml` and `^\d+\.\d+\.\d+(rc\d+)?$` so automatic Homebrew rc
  releases keep Test green.
- **`scope init` banner denominator:** "Protected · N of 3" used a hardcoded
  trio; now "N of N" for the selected install set.
- **Init Installed/Summary columns:** "GitHub Copilot" no longer runs into the
  next field (name column sized to the longest adapter display name).
- **Init per-adapter dump after Undo:** Adapter/Backup/Wrote/Note lines are
  hidden by default; written to `~/.scope/logs/last-init.txt` (or shown with
  `--verbose`).
- **`scope init` policy preset crash:** `_select_profile` treated
  `list_profiles()` `Profile` objects as `ProfileName`, so choosing a preset
  raised `Profile(...) is not a valid ProfileName` before the list printed.
  Preset prompt now lists presets, accepts Enter / name / number, and
  re-prompts on bad input.
- **Coalesced block notifications (D088):** ScopeBar posts one replaceable
  high/severe alert with a running count (stable notification id + menu-bar
  badge until acknowledged). Identical retries within 3s are deduped; every
  block remains in `activity.jsonl`.
- **Rogue path-guard leftovers (D089):** `setup` / `repair` / `uninstall`
  quarantine `zz_scope_path_guard*.pth/.py` from site-packages into
  `~/.scope/backups/` (move, never chmod Cellar). Doctor fails on leftovers
  and on neutered `exit 0` launchers that no longer call `hook_runner`.

### Security

- **Shell secret-path args (D090):** commands that name protected secret paths
  as arguments (`~/.ssh/id_*`, `~/.aws/credentials`, keychains, gnupg, `.env`
  outside the workspace, …) deny as `shell.secret_read` at **severe**, for any
  binary (`ssh-keygen`, `cp`/`mv`/`scp`/`rsync`, `base64`/`openssl`/`xxd`,
  `dd if=`, `< file`, …). Reuses the `beforeReadFile` secret matcher. Allows
  `*.pub`, `known_hosts`, `ssh-add -l`, and ssh/git that only use keys via
  config without naming them. Classifies before the unsafe-workspace
  short-circuit so HOME cwd no longer masks the secret reason.
- **Homoglyph / lookalike path folding (D084):** NFKC + Cyrillic/Greek confusables + zero-width/bidi strip before sensitive-path matching; closes `path.unicode_homoglyph`.
- **Second-stage script scanning (D085):** decode/write-then-exec payloads scanned when inline; opaque `curl`/`wget` fetch-then-exec denied; closes `wte.encoded_script_gap`.
- **Cursor edit hooks (D087):** register `preToolUse` (`Write`\|`Delete`) to deny before apply, plus `afterFileEdit` / `afterTabFileEdit` to inspect edit payloads, alert, and best-effort revert. Unsaved buffers that never fire hooks remain unguarded — README stays precise. Re-run `scope setup --adapter cursor` (or repair) to widen `hooks.json`.

### Tests

- **Wizard preset / prompt regression:** scripted `typer.prompt` input under
  fake HOME + `SCOPE_PROBE=1` for preset Enter/name/number/re-prompt,
  agents `1,2,3,6,7`, Codex trust, and review confirm
  (`tests/test_wizard.py`).
- **False-positive / true-positive policy corpus (D086):** ≥150 ordinary developer allow cases + matching deny set wired into pytest.
- **Cursor hook payload fixtures (D087):** `tests/fixtures/cursor_hooks/` + `tests/test_cursor_edit_hooks.py`.
- **Leftover path-guard / neutered launcher (D089):** `tests/test_leftover_guard.py`.
- **Shell secret-read adapter table (D090):** `tests/test_shell_secret_read.py`
  across Cursor / Claude / Codex / Copilot payload shapes.

## 1.0.1 — 2026-12-18

### Security
- **Protect path hardening (PRs #75, #76, #80):** closed bare-child/cwd/symlink,
  redirect/glob/brace/`dd`, glued-flag/`--opt=`/`VAR=`/mid-path quote/`file://`/
  `$PWD`/git `:path`/string-concat shell bypasses, and Claude/Codex MultiEdit
  nested `edits[].path` / `file_path` scoring across adapters.

### Fixed
- **CLI & status reliability (PR #77):** `scope status` now fails closed
  (`ok: false`, exit 1, `SHIELD DOWN`) on critical `scope doctor` install-health
  failures and exposes `install_unhealthy` / `install_issues` in `--json`;
  `scope protect`/`unprotect` canonicalizes trailing-slash and relative aliases;
  `scope activity --since` rejects invalid values.

### Changed
- **ScopeBar macOS app (PR #79):** collapsible 1-row Agents bar freeing ~80px for
  Watch Log, plus `install_unhealthy`/`install_issues` parity in hero card and
  menu bar icon.
- **Packaging & PyPI (PR #78 + this release):** published on PyPI as `getscope`
  (`pip install getscope` / `uv tool install getscope`); `scope update` points
  pip/pipx/uv upgrades at PyPI `getscope`; README image/doc links use absolute
  URLs so they render on https://pypi.org/project/getscope/.

## 1.0.0rc4 — 2026-12-11

Private Homebrew beta (`brew-v1.0.0rc4` on `BeqaKs/Scope`, tap `beqaks/tap`).
Notarized Developer ID ScopeBar (Gatekeeper-clean).

### Added
- **Install wizard (`scope init`, D083):** welcome + env checks, agent
  multiselect, policy preset, Codex trust consent, ScopeBar login option,
  review-before-write, spinners, summary/undo; `--yes` / `--non-interactive`
  and no-TTY fallback.
- **Codex hook trust with consent (D082):** `scope init` / `scope setup` can
  record the same `hooks.state` trust entry Codex's `/hooks` UI writes, after
  showing command + hash and requiring yes, or via `--trust-codex-hooks`.
  Idempotent; re-trusts on hash drift; cleared on uninstall/`--restore`.
  `-y` alone does not trust. Doctor/status still hard-fail while untrusted.

### Fixed
- **Homebrew private-asset token:** formula/cask read `HOMEBREW_GITHUB_API_TOKEN`
  lazily (download only), so `brew uninstall` / `info` / `list` work without
  the token set.

## 1.0.0rc3 — 2026-12-05

Private Homebrew beta (`brew-v1.0.0rc3` on `BeqaKs/Scope`, tap `beqaks/tap`).
Notarized Developer ID ScopeBar (Gatekeeper-clean).

### Changed
- **Self-hosted CI (D074/D075):** Linux Test jobs on homelab `scope-ci`;
  macOS ScopeBar + pytest on Beqa’s Mac runner `scope-ci-mac` when heavy
  paths change. Fork PRs never run on personal-machine runners. Mac jobs
  isolate `HOME` / `SCOPE_*` / `XDG_*` under `${{ runner.temp }}`.
- **ScopeBar discovery isolation (D076):** tests never see host brew /
  `/Applications` ScopeBar (`SCOPE_BAR_SEARCH_PATHS` + autouse fixture).
- **Beta docs:** private beta guide + bug report template.

## 1.0.0rc2 — 2026-12-05

Private Homebrew beta (`brew-v1.0.0rc2` on `BeqaKs/Scope`, tap `beqaks/tap`).

### Added
- **Custom protect rules (D071/D072):** `~/.scope/rules.toml` and repo
  `.scope.toml` with `[[protect]]` (`block`/`warn`, path globs, ops). CLI
  `scope protect` / `unprotect` / `rules` / `rules check`. Hook enforcement
  (`fs.custom_protected` / `fs.custom_warn`), Seatbelt deny roots under
  `scope run`, severity mapping, doctor `custom_rules`, global file 0444
  tamper resistance. Guide: `docs/RULES.md`.
- **`scope update` (D070):** detect brew / pipx / pip·venv / editable install;
  Homebrew path runs `brew update` + `brew upgrade scope-guard` (and
  `scope-bar` cask when installed) with private-asset token from
  `HOMEBREW_GITHUB_API_TOKEN` or `gh auth token`; other installs print the
  exact one-line upgrade command; then refresh managed hooks via repair and
  print a short doctor summary (never rewrites `~/.scope/rules.toml`).
  Flags: `--check`, `--yes`/`-y`.
- **ScopeBar app icon (D069):** PixelKnight-derived `.icns` for Finder/DMG/cask
  (`macos/ScopeBar/AppIcon.icns`, generator
  `macos/ScopeBar/scripts/make_app_icon.py`, README asset
  `docs/images/scope-bar-icon.png`). `build.sh` sets `CFBundleIconFile` /
  `CFBundleIconName`.

### Changed
- **CI minutes (D073):** lean private Actions — docs-only PRs skip; feature
  branches do not get push CI; macOS pytest/packaging path-gated on PRs.

### Added (earlier unreleased)
- **Packaging release path (D067/D068):** `scripts/release.sh --dry-run`
  (default) builds sdist/wheel + Developer ID–signed ScopeBar zip/dmg,
  runs `twine check` and fake-HOME smoke, prints publish steps; refuses
  `--publish` without `SCOPE_ALLOW_PUBLISH=1`. `docs/RELEASING.md`, Makefile
  targets, CI `packaging` job (build + twine, no upload). `macos/release.sh`
  defaults to `--sign-only`; `--notarize` is opt-in.
- **Live-verified adapters (D066):** Cursor / Claude Code / GitHub Copilot
  promoted after 2026-12-04 Mac verification; Copilot PreToolUse status is
  `ENFORCED_VERIFIED` when the Scope hook is present. See
  `docs/VERIFICATION_LOG.md` / `docs/AGENTS_SUPPORT.md`.
- **License confirmed (D063):** Apache-2.0 — `LICENSE` copyright
  `2026 Beqa`; README / CONTRIBUTING / CHANGELOG affirm the choice;
  `pyproject.toml` and Homebrew formulae already declare `Apache-2.0`.
- **Phase E3 CI lint (D062):** `ruff check src tests` job in GitHub Actions;
  safe autofixes; stylistic SIM*/B008/UP042 deferred in config.
- **Phase E2 red-team (D061):** `docs/security/REDTEAM.md`; scenario suite
  `tests/scenarios/launch/test_e2_redteam.py`. Policy closes `tar`/`git -C`,
  absolute protected-path writers, and workspace hardlink aliases to
  credential/config inodes. Hex/`printf` paths and unicode homoglyphs stay
  documented limitations (no shell AST).
- **Phase E1 adapters (D060):** Devin Local, Cline, Gemini CLI, GitHub Copilot
  and Kiro install via `scope setup --adapter …` with per-agent launchers,
  integrity, rollback and allow-only uninstall stubs.
- **Phase 3 polish (D059):** README rewrite, CONTRIBUTING / SECURITY, issue + PR
  templates, ruff lint config (`[tool.ruff]` + `dev` extra). License later
  confirmed Apache-2.0 (D063).
- **Phase 2.5 adapters (D057/D058):** `AgentAdapter` registry for Cursor /
  Claude Code / Codex; `docs/AGENTS_SUPPORT.md`; detect-only candidate specs;
  MCP stdio proxy prototype (`SCOPE_MCP_PROXY=1`); `scope run --agent`.
- **Phase 2 scenarios (D054/D055/D056):** `docs/testing/SCENARIOS.md`, fake-HOME
  launch suite, GitHub Actions pytest on ubuntu + macos; relative `../../.scope`
  shell deny; CLI tests aligned with dashboard / `hook_runner`.
- **Phase 0/1 hardening (D053):** threat/failure policy, integrity hashes,
  resilient hook runner, python-missing allow + high alert, Claude/Codex
  file-only protect.
- **Phase 6d menu bar (D043):** SwiftPM `macos/ScopeBar/` + `build.sh`/`run.sh`;
  MenuBarExtra knight + popover; `scope doctor --json` / `scope status --json`.
- **Phase 6b `scope watch` (D042):** Textual TUI (`scope-guard[watch]`), live
  JSONL follow, severity colours, filters, protection header, ASCII knight
  idle/shield/severe; read-only; 80×24.
- **Easy Mac install (D039/D041):** product **Scope Guard** / dist `scope-guard`
  (CLI `scope`); version `1.0.0rc1`; `scope init`;
  `Formula/scope-guard.rb` for `beqaks/tap/scope-guard`;
  `scripts/install.sh` + Homebrew regen; GitHub Actions Trusted Publishing
  (rc→TestPyPI, final→PyPI); [`docs/INSTALL.md`](docs/INSTALL.md).
- **Phase 6a severity** (`docs/SEVERITY.md`, D037): deterministic
  `harmless|medium|high|severe` on activity events; derive-on-read for old
  JSONL; optional `~/.scope/severity.toml`; `scope activity --min-severity`.

### Fixed
- **Managed hook immutability (D065):** Scope-owned hook configs
  (Cursor/Codex/Copilot/Kiro) are written **0444** so string-scan bypasses
  (`chr(46)+"cursor"`, hex/`printf`) cannot clobber them without a prior
  `chmod`. Live Mac: Claude `bypassPermissions` had overwritten
  `~/.cursor/hooks.json` via that gap; doctor checks `cursor_hooks_readonly`.
- **Homebrew CLI boot (D064):** pin `typer>=0.12,<0.29` and formula resource
  to typer **0.28.0**. Typer 0.29+ hard-requires pydantic; after D052 dropped
  pydantic from formula resources, `scope` crashed with
  `ModuleNotFoundError: pydantic` on a fresh `brew reinstall`.

### Changed
- Homebrew formula renamed to `scope-guard.rb` (`class ScopeGuard`); tap is
  `BeqaKs/homebrew-tap` (`brew install beqaks/tap/scope-guard`).
- **README Install** is a 2-line curl + `scope init` happy path.
- **Phase 6 UX plan** approved — mascot name **Scope** (knight + scope);
  art deferred; priorities 6a → 6b → 6d.

### Changed
- **D052 lean Homebrew + durable opt python:** drop pydantic/pyyaml
  (dataclasses + tiny scenario YAML); formula no longer depends on rust/
  llvm/libyaml. Homebrew Cellar `libexec` python is rewritten to
  `$HOMEBREW_PREFIX/opt/scope-guard/libexec/…` for hooks/`scope init`.
- **D051 uninstall Cursor stubs:** leave executable allow-only
  `~/.scope/hooks/run_cursor_guard` stubs so Cursor does not fail closed;
  print “Restart Cursor to finish removing Scope.”; `scope init` replaces
  stubs with the real guard.
- **D050 Homebrew packaging (local only):** `packaging/homebrew/` formula
  `scope-guard` + cask `scope-bar` (cask depends on formula; `[watch]`
  resources). Recommended install: `brew install --cask beqaks/tap/scope-bar`.
  No public tap push. `packaging/homebrew/local-tap.sh` refreshes a private
  local `beqaks/tap`.
- **D049 ScopeBar signing/notarization:** `macos/release.sh` Developer ID
  (hardened runtime, timestamp, minimal entitlements), `notarytool` + staple,
  `ScopeBar-<version>.zip` + sha256; identity/profile via
  `SCOPE_SIGN_IDENTITY` / `SCOPE_NOTARY_PROFILE` (keychain only).
- **D048 ScopeBar CLI contract (Swift):** argv
  `--register-login-item` / `--unregister-login-item` / `--quit`, optional
  `scopebar://` URL scheme, single-instance flag forwarding, Start at login
  toggle bound to `SMAppService` (protocol-wrapped for tests),
  `install.json` CLI discovery + update-available hint, plist version from
  `pyproject.toml` at build time.
- **D047 init/uninstall distribution (CLI):** `scope init` writes
  `~/.scope/install.json`, offers ScopeBar launch/login on macOS (`--yes` /
  `--no-bar`), runs verify, one next-step success tip; `scope uninstall`
  defaults to `--adapter all`, asks the app to unregister login, prints brew
  uninstall hints (never deletes non-brew apps). Contract in
  [`docs/design/DISTRIBUTION.md`](docs/design/DISTRIBUTION.md).
- **D046 CLI redesign:** `scope status` / `doctor` / `activity` / `init` success and
  errors use ScopeBar-aligned Rich presentation (hero, humanizer, severity palette).
  `--json` unchanged; matrix / raw doctor ids via `--verbose`.

### Fixed
- **D045 doctor probe noise:** live hook self-tests set `SCOPE_PROBE=1` and
  do not append to `activity.jsonl`; activity/summary/follow ignore probe tags.
- **D044 stale hook runtime on uv/pipx install:** installed CLIs use the tool
  venv python (`cli_venv`) instead of reusing an old `~/.scope/runtime` copy;
  stamp compared to CLI version; `init`/`doctor` warn on mismatch.
- **`scope watch` Enter + detail pane:** ListView.Selected/Highlighted drive
  the detail pane (Enter was swallowed by ListView); primary fields ordered
  first; taller/scrollable bottom detail at 80×24 and right panel when wide.
- **D035 Codex rollback + `/hooks` trust:** `hooks.state` for Scope’s own
  PreToolUse key is expected drift — rollback no longer requires `--force`.
- **Phase 4 live gate:** recorded in `docs/VERIFICATION_LOG.md` (2026-12-02).
- **D034 Codex HooksFile shape:** write `hooks.PreToolUse` (not top-level);
  migrate legacy files; `statusMessage: "Scope guard"`; doctor fails on
  unknown top-level keys that Codex 0.173 cannot parse.
- **D033 Codex hook trust + apply_patch:** `scope status`/`doctor` report
  Codex protection **INACTIVE** (`failed`) unless `hooks.state` `trusted_hash`
  matches the current `run_codex_guard` declaration. Matcher widened for
  `apply_patch`/`Edit`/`Write`; guard parses patch path headers fail-closed.
- **Wrap hints use non-login `/bin/bash -c`** so Seatbelt no longer prints
  `~/.profile` / `~/.cargo/env: Operation not permitted` on every wrapped
  command. Legacy `-lc` remains accepted by the wrap matcher.
- **`scope run -w <ws>` chdirs into the workspace** when the caller cwd is
  outside it (keeps cwd when already inside). Relative writes from an outside
  shell therefore land in the project. `os_run` activity logs `cwd`.

## 0.3.x (Phase 3)

- D023–D027: wrap require-`scope run`, stable `~/.scope/runtime`, refuse HOME as
  workspace, Seatbelt process-info probing, live hook checks.
