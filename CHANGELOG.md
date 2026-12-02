# Changelog

## Unreleased

### Added
- **Easy Mac install (D039):** dist name `scope-guard` (CLI stays `scope`);
  `scope init` / `setup --interactive`; `uninstall --adapter all`;
  `Formula/scope.rb` + `scripts/homebrew_update_formula.sh` +
  `scripts/install.sh` (brew → pipx → uv); [`docs/INSTALL.md`](docs/INSTALL.md).
- **Phase 6a severity** (`docs/SEVERITY.md`, D037): deterministic
  `harmless|medium|high|severe` on activity events; derive-on-read for old
  JSONL; optional `~/.scope/severity.toml`; `scope activity --min-severity`.

### Changed
- **README Install** is a 2-line curl + `scope init` happy path.
- **Phase 6 UX plan** approved — mascot name **Scope** (knight + scope);
  art deferred; priorities 6a → 6b → 6d.

### Fixed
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
