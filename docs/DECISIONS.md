# Scope — Decisions (Phase 0)

Format: short ADR-style entries. Append-only.

## D001 — Phase 0 only; stop for review

- **Decision:** Deliver research docs + minimal PoC; do not start Phase 1 implementation of `src/scope` CLI.
- **Why:** Spec gate: at least one meaningful restriction genuinely enforced, then human review.
- **Date:** 2026-12-01

## D002 — First integration target is Cursor

- **Decision:** Phase 1 adapter #1 = Cursor.
- **Why:** Primary user workflow; richest fragmented config surface (hooks + sandbox + permissions); PoC hook shape matches Cursor JSON.
- **Alternatives considered:** Claude Code (stronger Bash sandbox docs), Codex (mature OS sandbox). Deferred to Phase 4 per roadmap, with optional earlier spike if review prefers.
- **Date:** 2026-12-01

## D003 — Linux PoC uses Landlock, not bubblewrap

- **Decision:** Verify Linux enforcement with Landlock ABI 4.
- **Why:** On the lab host, `bwrap` fails with `setting up uid map: Permission denied` while `kernel.apparmor_restrict_unprivileged_userns=1`. Landlock blocked credential read and out-of-workspace write without root.
- **Consequence:** Docs must not claim bwrap works on this machine; product should feature-detect bwrap vs Landlock later.
- **Date:** 2026-12-01

## D004 — macOS PoC uses Seatbelt / `sandbox-exec`

- **Decision:** Ship `sandbox-exec` profile + `scripts/poc_macos.sh` as the macOS proof path.
- **Why:** Still the practical API for custom process-tree profiles; used by Codex and others despite deprecation warning.
- **Consequence:** All macOS results labeled **NOT YET VERIFIED ON macOS** until Beqa runs the script.
- **Date:** 2026-12-01

## D005 — No LLM in authorize path

- **Decision:** Policy decisions are deterministic rules; classifiers may advise later but must not be the sole gate for sensitive ops.
- **Why:** Product principle; contrasts with classifier-heavy runtime tools.
- **Date:** 2026-12-01

## D006 — Minimal Python stack via uv

- **Decision:** `uv` + venv; pytest (+ stdlib). Avoid Docker, FastAPI, Postgres.
- **Why:** Homelab RAM limits; local-first MVP.
- **Date:** 2026-12-01

## D007 — Honest coverage labels

- **Decision:** Public statuses are only: enforced-verified / configured-unverified / advisory / unsupported / failed.
- **Why:** Spec forbids unqualified green checks.
- **Date:** 2026-12-01

## D008 — macOS Seatbelt profile needs dyld/Cryptex + realpath

- **Decision:** Rewrite `poc/profiles/scope_poc.sb` with Codex-inspired process/sysctl/mach/device defaults, Cryptex read/map paths, broad `file-read-metadata`, and `os.path.realpath` substitution; keep deny rules after allows; improve failure reporting.
- **Why:** Beqa’s first macOS 27.0.1 run exited with `returncode=-6` (SIGABRT), empty stdout/stderr. `sandbox-exec -p '(version 1)(allow default)' /bin/echo ok` worked, so the minimal deny-default profile was aborting before `/bin/sh` produced output.
- **Consequence:** Re-verified on the same Mac at commit `0857abc` — Seatbelt PoC is `enforced-verified` (2026-12-01, macOS 27.0.1). Login-shell `~/.profile` reads were denied under the profile; track as Phase 1+ usability work.
- **Date:** 2026-12-01

## D009 — Phase 0 review approved; start Phase 1

- **Decision:** Proceed with Phase 1 foundation. Confirmed: D002 Cursor-first, D003 Landlock on Linux, D004 Seatbelt for MVP.
- **Date:** 2026-12-01

## D010 — Preserve original_backup_id across profile switches

- **Decision:** `state.json` keeps `original_backup_id` from the first pre-Scope snapshot; `backup_id` tracks the latest snapshot. `rollback` / `uninstall --restore` use the original.
- **Why:** Profile switches must not lose the user’s pre-Scope Cursor config.
- **Date:** 2026-12-01

## D011 — Phase 1 writes user-level ~/.cursor only by default

- **Decision:** Apply merges to `$HOME/.cursor/{hooks,sandbox,permissions}.json`. Optional `--project` detects project `.cursor` but does not yet write project files.
- **Why:** Smallest complete Phase 1 increment; project-level writes can follow once user-level rollback is proven.
- **Confirmed:** Phase 2 keeps user-level only — no project `.cursor` writes.
- **Date:** 2026-12-01

## D012 — Phase 1 verified; Phase 2 approved

- **Decision:** Start Phase 2 runtime protection.
- **Evidence:** Beqa Mac fake-HOME verification at `f180c82` (setup/status/profile/rollback; permissions restored; Scope-created files removed).
- **Date:** 2026-12-01

## D013 — Seatbelt allows read-only login-shell rc files

- **Decision:** Under Scope Seatbelt wraps, allow **read-only** access to `~/.profile`, `~/.zprofile`, `~/.zshrc`, `~/.bash_profile`, `~/.bashrc`. Never allow writes to them.
- **Why:** PoC run blocked `~/.profile` and broke login-shell startup UX.
- **Date:** 2026-12-01

## D014 — Managed-key tracking lives under ~/.scope only

- **Decision:** Stop embedding `_scopeManaged` / `_scopeManagedKeys` in Cursor JSON. Track managed keys in `~/.scope/managed/cursor_user.json`. Migrate on next setup/profile apply or rollback/uninstall.
- **Date:** 2026-12-01

## D015 — Strict hook `ask` stays unverified

- **Decision:** Do not advertise or emit `permission: ask` for `beforeShellExecution` until a verification check proves Cursor honors it. Status label: `configured-unverified`. Hook decisions remain allow/deny only.
- **Date:** 2026-12-01

## D016 — Hardlink gap: OS create-deny + cheap preflight

- **Decision:**
  1. **Seatbelt:** deny `file-link` by default; allow only under the workspace; also `file-link` on protected trees. `ln ~/.ssh/… ws/x` under `scope run` must fail. In-workspace `ln` is allowed when the profile permits that granularity; if a platform blocks it, document the trade-off (do not weaken protected create-deny).
  2. **Preflight** (`scope run`, `scope verify` probes, `scope status` cwd scan): walk the workspace (skip `.git` / `node_modules` / `.venv` / caches; cap file counts) and flag regular files with `st_nlink > 1` whose `(st_dev, st_ino)` matches a protected file (`~/.ssh`, `~/.aws`, `~/.config/gh`, `~/.gnupg`, keychain trees, `.env` outside the workspace).
  3. **Profile policy:** `balanced` / `autonomous` → **warn** and continue; `strict` → **refuse** (`scope run` exit 2).
  4. **Landlock:** same preflight. Creation from protected→workspace is expected to fail when `REFER` is handled and `$HOME` is not allowed; pre-existing aliases may still be readable via the workspace path — preflight is mandatory.
- **Why:** Path-based sandboxes do not reliably stop *reading* a hardlink alias planted before the sandbox starts.
- **Date:** 2026-12-01

## D017 — Opt-in shell wrap via `scope run`

- **Decision:** `wrap_shell_via_scope_run` defaults **off**. Enable with `scope setup --wrap-shell` / `scope profile … --wrap-shell`. When on, the Cursor hook may return `updatedCommand` rewriting allowed shell to `python -m scope run -w <ws> -- /bin/bash -lc '…'`. Status/doctor stay **`configured-unverified`** while wrap is on (rewriter probe optional detail); see D021 — never claim Cursor honors `updatedCommand` without end-to-end proof.
- **Why:** Beqa-approved “wrapping by default” is offered behind an explicit flag so rollback and non-wrap workflows stay safe.
- **Date:** 2026-12-01

## D018 — Activity query skips corrupt JSONL lines

- **Decision:** `scope activity` / `scope log` skip unparseable lines, count them (`lines_bad`), and still return valid events. Output is re-redacted; never print secret material.
- **Date:** 2026-12-01

## D019 — Named verify scenarios are temp-fixture only

- **Decision:** `scope verify --scenario|--all|--list` runs builtin YAML under `src/scope/verification/builtin_scenarios/` plus `~/.scope/scenarios/*.yaml`. Always uses a temp fake HOME/workspace (or explicit temps in tests). Never touches the real `~/.cursor` or real credentials.
- **Date:** 2026-12-01

## D020 — Doctor never claims enforced-verified without probes

- **Decision:** `scope doctor` may show `enforced-verified` for `last_verify` only when a fresh `last_verify.json` includes the core FS probe set. All other doctor rows stay configured/advisory/unsupported/failed as appropriate. (Shell wrap: see D021.)
- **Date:** 2026-12-01

## D021 — Shell wrap rewriter ≠ Cursor-side enforcement

- **Decision:** The `wrap_shell_rewriter_active` probe only proves Scope emits a correct `updatedCommand`. Doctor and status must label shell wrap **`configured-unverified`** with detail **"Cursor-side honoring not verified"** until an end-to-end host proof exists. Never `enforced-verified` from the rewriter probe alone.
- **Integrity checks:** Passed presence/hash checks (install, hooks, guard, manifest, sandbox binary, profile load) keep the `configured-unverified` label but use an `ok: …` detail prefix so they read as healthy integrity, not implied OS enforcement.
- **Date:** 2026-12-01

## D022 — OS sandbox denials in activity history

- **Decision:** `scope run` classifies sandbox denials via stderr markers (`Operation not permitted`, `Permission denied`, etc.) as **observed**, or via sensitive argv + nonzero rc as **inferred**. Events get `permission=deny`, `blocked=true`, `rule_id=os.sandbox_deny`, and a redacted reason. `scope activity --blocked` and report top-blocked counts include these and hook `policy_decision` denials. Ordinary nonzero exits without markers/sensitive paths are not treated as blocks.
- **Date:** 2026-12-01

## D023 — Cursor 3.30.14 does not honor beforeShellExecution updatedCommand

- **Decision:** Record real-host evidence (2026-12-01, Beqa Mac, Cursor 3.30.14 IDE Agents Window): hook fired and returned `updatedCommand`, but parent stayed `Cursor Helper (Plugin): extension-host Agents Window`, no `os_run`, and `~/scope-canary.txt` was written outside the workspace. **`shell_wrap` status/doctor: `failed` (known version) / `unsupported` (unproven versions) — never `enforced-verified`.** `--wrap-shell` now means **require `scope run`**: the hook **denies** any shell not already wrapped as `scope run -w <workspace> -- …`, with `agent_message` containing the exact wrapped command. `-w` must equal the hook workspace (reject `-w /`, `-w ~` when those are not the workspace).
- **Date:** 2026-12-01

## D024 — Stable hook interpreter path

- **Decision:** `hooks.json` must not point at ephemeral interpreters (`/var/folders/…`, `/tmp/…`) or brew Cellar versioned paths. Setup installs `~/.scope/hooks/run_cursor_guard` referencing a durable interpreter — see D026.
- **Date:** 2026-12-01

## D025 — Shell write-outside-workspace policy

- **Decision:** Detect shell redirects (`>`/`>>`), `tee`, and `cp`/`mv`/`touch`/`mkdir` (etc.) targets outside the workspace (`~`, `$HOME`, absolute, `../`). **Deny** in balanced+strict (`shell.write_outside_workspace`); **allow** in autonomous (documented soft gap). Evidence: inferred.
- **Date:** 2026-12-01

## D026 — Dedicated hook runtime venv (no Cellar / no source PYTHONPATH)

- **Context:** d659e0d on Beqa Mac: `run_cursor_guard` exec'd `/opt/homebrew/Cellar/python@3.14/…/python3.14` (venv base) with `PYTHONPATH=<clone>/src`. That interpreter has no pydantic → every hook fail-closed (`ModuleNotFoundError`); Cellar path breaks on `brew upgrade`; PYTHONPATH dies when the clone is removed.
- **Decision:** Setup creates/updates `~/.scope/runtime` (`python -m venv` from a stable shim such as `/opt/homebrew/bin/python3` or `/usr/bin/python3`, never a Cellar path), installs Scope non-editable into it, and the launcher execs `~/.scope/runtime/bin/python -m scope.adapters.cursor.guard` with **no** `PYTHONPATH`. If runtime creation or a live hook probe fails, setup **refuses** to write `hooks.json` (or auto-restores after a post-write failure). Rollback/uninstall removes the runtime. Doctor check `hook_live` runs the same minimal-env probe.
- **Date:** 2026-12-01

## D027 — Never sandbox HOME (or other unsafe workspace roots)

- **Context:** Real Cursor 3.30.14 Agents Window test (Beqa Mac, wrap mode): deny-until-wrapped worked, but the hook treated **HOME** as the workspace (`-w $HOME`). The agent complied; Seatbelt then allowed writes across `$HOME` (only protected subtrees denied). Root cause: workspace selection fell through to cwd/HOME when Cursor’s effective roots/cwd were HOME; the matcher accepted `-w` HOME because it matched those roots.
- **Decision:** Hard refuse as a workspace (hook, hint builder, matcher, and `scope run`): `/`, HOME itself, any ancestor of HOME, `/Users`/`/home`, `/tmp`/`/private/var` roots, and protected top-level home dirs (`~/.ssh`, `~/.cursor`, `~/.scope`, `~/Library`, `~/Desktop|Documents|Downloads`, …). Deny with a clear “open a project folder…” message and **no** wrap hint. Select workspace from `workspace_roots` first, then `cwd`; **never** fall back to HOME. Log redacted payload key names + roots/cwd on each policy decision.
- **Date:** 2026-12-01

## D028 — Shared adapter interface + activity adapter field

- **Decision:** All agents implement detect / apply / status / rollback against `adapters/base.py`. Cursor refactored onto it with no intentional behavior change. Every `activity.jsonl` event from an adapter includes `adapter` (`cursor` | `claude_code` | `codex`).
- **Date:** 2026-12-01

## D029 — Claude Code PreToolUse adapter

- **Decision:** Install fail-closed PreToolUse command hooks in `~/.claude/settings.json` (matcher `Bash|Write|Edit|Read|NotebookEdit|MultiEdit`, `onFailure=block`). Reuse the shared policy engine + D027. Preserve `permissions.deny`/`ask` exactly; may tighten `blockWritesOutsideWorkingDirectories` only. **Do not rely on `updatedInput` rewrite** until a live Mac session proves it — wrap mode = deny-until-`scope run` with `/bin/bash -c` hints (same honesty as D023).
- **Date:** 2026-12-01

## D030 — Codex sandbox mapping + optional hooks

- **Decision:** Map Scope profiles onto Codex `sandbox_mode` / `approval_policy` in `~/.codex/config.toml` with tighten-only semantics. Detect **CLI and app separately** and report honestly when `codex` is missing from PATH. Optionally install `~/.codex/hooks.json` PreToolUse; Codex requires `/hooks` trust (see D033). Never loosen existing Codex settings.
- **Date:** 2026-12-01

## D031 — Never emit PreToolUse permissionDecision allow (preserve provider limits)

- **Context:** Beqa Mac (9b7acb2): Claude Code PreToolUse `permissionDecision: "allow"` skipped Claude’s own ask prompts / user `ask:` rules — Scope was loosening provider limits.
- **Decision:** Claude Code and Codex hooks emit **deny** (exit 2 + JSON) or optional explicit **ask** only. Policy **allow** → exit **0** with **empty stdout** (documented no-decision / normal permission flow). Never emit `permissionDecision: "allow"`.
- **Cursor:** Keep emitting `permission: "allow"` JSON. Cursor docs: exit 0 with invalid/empty JSON can block under `failClosed`. Forum evidence (Cursor staff): hook `allow`/`ask` do **not** reliably bypass Cursor’s own approval/allowlist — only `deny` is enforced. Prefer no-op if Cursor later documents a silent allow; until then JSON allow is required and does not loosen Cursor limits the way Claude’s allow does.
- **Date:** 2026-12-01

## D032 — Runtime stamp hashes all package .py files

- **Context:** After pulling eb0d87c, Mac `scope setup` reused `~/.scope/runtime` (Rebuild runtime: False) with stale installed guard code that still emitted `permissionDecision: allow`. Stamp only hashed `pyproject.toml` + `__init__.py`.
- **Decision:** `compute_source_hash` hashes `pyproject.toml`, optional `uv.lock`, and **every `*.py` under `src/scope` (or `scope/`)**. Stamp mismatch → rebuild. Doctor check `runtime_source` flags stale runtime vs checkout. Tests must not leak `SCOPE_*` across cases (autouse clear + monkeypatch).
- **Date:** 2026-12-01

## D033 — Codex hook trust detection + apply_patch matcher

- **Context:** Live Codex 0.173.0 (Mac, Scope b7758c2): Scope hook listed but never invoked — no `hooks.state` `trusted_hash`. A `sed ~/.ssh/known_hosts` read went through. Matcher was `Bash|shell|Shell` only; file edits via `apply_patch` (aliases Edit/Write) bypassed Scope.
- **Decision:** `scope status` / `scope doctor` compute the current Scope hook declaration hash (Codex 0.173 `NormalizedHookIdentity` → TOML → sorted JSON → `sha256:<hex>`) and require a matching `hooks.state."<hooks.json>:pre_tool_use:g:h".trusted_hash`. Missing or stale → **FAILED / INACTIVE** (doctor exits non-zero). Never auto-write trust; never suggest `--dangerously-bypass-hook-trust`. After `scope setup --adapter codex`, print `/hooks` trust steps. Widen matcher to `Bash|shell|Shell|apply_patch|Edit|Write`. Guard parses apply_patch path headers (Add/Update/Delete/Move), deny sensitive/outside-workspace, fail closed on unparseable patches.
- **Date:** 2026-12-02

## D034 — Codex hooks.json must be HooksFile-shaped

- **Context:** Live Mac on 7b725f5: Scope wrote `PreToolUse` at the **top level** of `~/.codex/hooks.json`. Codex 0.173 parses that file as `HooksFile` (`deny_unknown_fields`; only `description` + `hooks`). Parse failed; `/hooks` showed only an Issues warning; the hook could never be trusted.
- **Decision:** Always write/merge under `{"hooks":{"PreToolUse":[...]}}`. Preserve `description` and other events. Migrate legacy top-level Scope files on setup; rollback restores the pre-setup bytes. Set handler `statusMessage: "Scope guard"` (valid 0.173 field; included in `NormalizedHookIdentity` / trust hash). Doctor validates HooksFile shape and **fails** on unknown top-level keys. Setup next-steps: `/hooks` → PreToolUse → select **Scope guard** → confirm `run_codex_guard` → trust.
- **Date:** 2026-12-02

## D035 — Codex rollback ignores Scope hooks.state trust drift

- **Context:** After `/hooks` trust, Codex writes `[hooks.state."<hooks.json>:pre_tool_use:0:0"]` (`trusted_hash`, `enabled`) into `config.toml`. `scope rollback --adapter codex` then exited 2 (“config changed after Scope’s last apply”).
- **Decision:** Conflict detection hashes `config.toml` with Scope-owned `hooks.state` keys (prefix `{hooks.json}:pre_tool_use:`) removed. That drift alone does not require `--force`; restore still replaces the file from backup (trust block goes away). Any other edit (including non-Scope `hooks.state` keys) still conflicts and needs `--force`.
- **Date:** 2026-12-02

## D036 — Phase 6 UX plan (pixel knight) — approved

- **Context:** After Phase 4 live gate, Beqa wants polished UX: severity, `scope watch`, and a macOS menu bar app. Design direction (2026-12-02): **pixel-art knight looking through a scope** (mascot name: **Scope**; no separate name) — playful OSS identity, **not** bold fintech UI. Art deferred (Beqa sources later); **6c is not a blocker**. Priorities: 6a → 6b → 6d.
- **Decision:** Implement per [`PHASE6_PLAN.md`](./PHASE6_PLAN.md) / [`SEVERITY.md`](./SEVERITY.md). Severity is deterministic in Python (no ML/LLM); UIs read local JSONL/follow only (**no default network listener**); Swift builds/signing on Beqa’s Mac only. Sub-phases stop for review.
- **Date:** 2026-12-02
- **Status:** plan approved; 6a implementing

## D037 — Activity severity levels (Phase 6a)

- **Decision:** Every activity event is classified `harmless` | `medium` | `high` | `severe` via `scope.activity.severity` (see [`SEVERITY.md`](./SEVERITY.md)). Writers add `severity`, `severity_reason`, `severity_version=1`. Readers **derive on read** for legacy JSONL. Optional validated `~/.scope/severity.toml` (`[rules]`, `[burst]`). Escalations: exfil-shape regex → severe; ≥5 highs / 10m / adapter → `burst_high`. `scope activity --min-severity` filters. No LLM.
- **Date:** 2026-12-02

## D039 — Easy Mac install packaging (pre-6b)

- **Context:** Before Phase 6b, Mac install should be one-liner friendly without agents creating repos/tags/releases or publishing PyPI.
- **Decision (updated 2026-12-17 Beqa):** Product name is **Scope Guard**; Homebrew formula stays **`scope-guard`**; PyPI distribution is **`getscope`** (`scope` taken; `scope-guard` rejected as too similar to `scopeguard`); CLI stays **`scope`**. `requires-python >=3.11`. First public release will be **`1.0.0`**; private Homebrew tags use `brew-v1.0.0rcN` (public `v*` still reserved for TestPyPI/PyPI). Homebrew formula is `Formula/scope-guard.rb` (`class ScopeGuard`) for tap **`BeqaKs/homebrew-tap`**: `brew install beqaks/tap/scope-guard`. Agents must **not** push the tap. First-run: `scope init` (alias `setup --interactive`); `uninstall --adapter all` restores backups. `scripts/install.sh` prefers brew → pipx → uv (no sudo). Docs: [`INSTALL.md`](./INSTALL.md).
- **Date:** 2026-12-02 (PyPI name → `getscope` 2026-12-17)

## D041 — PyPI Trusted Publishing (OIDC) for Scope Guard

- **Context:** Windows/Linux will install from PyPI later; no API tokens in the repo.
- **Decision:** `.github/workflows/release.yml` builds sdist+wheel on `v*` tag push. Tags containing `rc` publish to **TestPyPI**; final tags publish to **PyPI**, both via `pypa/gh-action-pypi-publish` + GitHub Environments `testpypi` / `pypi` and PyPI Trusted Publishing (OIDC). Beqa creates accounts and pending trusted publishers for project `getscope` (see [`INSTALL.md`](./INSTALL.md)). Agents do not cut tags or publish.
- **Date:** 2026-12-02 (project name → `getscope` 2026-12-17)

## D042 — Phase 6b `scope watch` (Textual)

- **Context:** Beqa approved 6a (Mac-verified). Next UX surface is a live terminal feed with the Scope knight.
- **Decision:** `scope watch` is a **read-only** Textual TUI (`getscope[watch]` optional extra; graceful install hint if missing; `textual` also listed under `dev` for tests). Lives under `src/scope/watch/` with knight art/state in `knight.py` (6c sprites swap frames only). Shared JSONL follow in `activity/follow.py` handles missing/truncate/rotate. Filters: adapter cycle, min severity, rule substring, text search. Header: severity counts + doctor protection (incl Codex INACTIVE). Knight: idle / shield-raise on deny / severe flash / inactive. Keys: `q f s r / p enter c ?`. Target **80×24**. No config or log writes from the UI.
- **Date:** 2026-12-02

## D043 — Phase 6d macOS menu bar (SwiftPM ScopeBar)

- **Context:** Beqa approved 6b on Mac. Menu bar is next (6c art still deferred).
- **Decision:** Ship a **SwiftPM** executable under `macos/ScopeBar/` (no `.xcodeproj` required). `macos/build.sh` produces `ScopeBar.app` with `LSUIElement=true` and ad-hoc `codesign -s -`; `macos/run.sh` launches it. Homelab writes Swift only — **build/test on Beqa’s Mac** (macOS 13+, Swift 5.9+). App: SwiftUI `MenuBarExtra`, knight states via `KnightSprite`/`KnightStateMachine` (6c PNG drop-in), popover (counts, events, agent status, quick actions), UserNotifications for high/severe (pausable), read-only JSONL + `scope doctor --json`, CLI discovery (`SCOPE_CLI` / PATH / `~/.local/bin`), optional `SMAppService` login item. Python adds `scope doctor --json` and `scope status --json`.
- **Date:** 2026-12-02

## D044 — Installed CLI hooks use tool venv (no stale ~/.scope/runtime copy)

- **Context:** Mac `scope init` from uv/pipx `1.0.0rc1` reused a leftover `~/.scope/runtime` stamped/imported as `0.4.0` (no severity). Cause: without a source tree, reuse compared the stamp only to the **runtime’s own** `scope.__version__` (always matches itself).
- **Decision:** Always compare against the **invoking CLI** version (`importlib.metadata` `getscope` / `scope.__version__`). When no source tree is found (installed dist), do **not** keep a separate package copy: stamp `mode=cli_venv` and point hook launchers at `sys.executable` of the tool venv (reject Cellar/ephemeral). Dev checkouts still build `~/.scope/runtime` from the tree. `scope init` / `scope doctor` print a loud WARNING (and doctor `runtime_source` **failed**) when stamp/runtime version ≠ CLI; fix with `scope setup --rebuild-runtime` / `scope init -y --rebuild-runtime`.
- **Date:** 2026-12-02

## D045 — Doctor/init hook probes must not write activity.jsonl

- **Context:** `scope doctor` (and setup/init live probes) ran real hook self-tests that logged policy denials (e.g. `workspace.unsafe` when cwd is `$HOME`) into `~/.scope/logs/activity.jsonl`. ScopeBar polled doctor and the feed filled with fake medium events.
- **Decision:** Live probes set ``SCOPE_PROBE=1``. `ActivityRecorder.emit` no-ops in probe mode (and when `probe=true`). `scope activity`, severity burst reads, watch follow, and summary counts skip probe-tagged lines. Probe results still appear in doctor output; the user activity log is unchanged.
- **Date:** 2026-12-02

## D046 — CLI presentation matches ScopeBar

- **Context:** Beqa approved the CLI redesign mocks (`docs/design/CLI_REDESIGN.md`, `6a6ca9b`). The old status/doctor/activity dumps looked like debug tables next to ScopeBar.
- **Decision:** Pretty TTY output uses `scope.ui` (Rich): hero knight + headlines for status/init, humanized doctor groups, activity with severity badges / collapse / relative time. `--json` payloads unchanged. `NO_COLOR` / non-TTY emit the same layout without ANSI/knight. Capability matrix and raw doctor ids behind `--verbose`.
- **Date:** 2026-12-02

## D047 — Init/uninstall drives ScopeBar via `open` + install.json

- **Context:** Distribution plan (`docs/design/DISTRIBUTION.md`) — non-technical Mac users need one `scope init` / `scope uninstall` path that also handles the menu bar login item without linking AppKit from Python.
- **Decision:** CLI writes `~/.scope/install.json` (`version`/`method`/`cli`/`app`). macOS init may `open -na ScopeBar.app --args --register-login-item`; uninstall uses `--unregister-login-item --quit`. Never delete non-brew `.app`s; print brew uninstall hints only. Swift side is D048.
- **Date:** 2026-12-02

## D048 — ScopeBar implements the CLI ↔ app contract

- **Context:** D047 shipped the Python half; ScopeBar must honor the flags, stay single-instance under `open -na`, and share semver with `pyproject.toml`.
- **Decision:** SwiftPM `ScopeBarCore` parses `--register-login-item` / `--unregister-login-item` / `--quit` and `scopebar://` URLs; `LoginItemServing` wraps `SMAppService.mainApp` (fake in tests); secondary instances forward via `DistributedNotificationCenter` then exit; dock **Start at login** reflects service status; prefer `install.json` for CLI path + update hint; `macos/build.sh` stamps `CFBundleShortVersionString` from `pyproject.toml`. No Developer ID / notarize / replace of `~/Applications/ScopeBar.app` in agent runs.
- **Date:** 2026-12-02

## D049 — ScopeBar Developer ID + notarization via release.sh

- **Context:** Beqa created a Developer ID Application certificate and a local
  `notarytool` keychain profile. Distribution D5 needs a repeatable Mac script
  without putting Team IDs, profile names, or credentials in git.
- **Decision:** `macos/build.sh` stays ad-hoc for daily work. `macos/release.sh` force-signs inside-out (no `--deep`) with hardened runtime + timestamp + `macos/ScopeBar.entitlements`, submits via `notarytool --keychain-profile`, staples, writes `macos/dist/ScopeBar-<version>.zip`, prints sha256. Identity/profile overridable with `SCOPE_SIGN_IDENTITY` / `SCOPE_NOTARY_PROFILE`. Never print or commit credentials; do not auto-install to `~/Applications`, tag, or publish the tap from the script.
- **Date:** 2026-12-02

## D050 — Homebrew packaging: cask depends on formula (local tap only)

- **Context:** Formula→cask `depends_on` is unsupported in Homebrew; Beqa needs a one-command Mac install without publishing the tap yet.
- **Decision:** Canonical files under `packaging/homebrew/`: formula `scope-guard` (virtualenv + locked `[watch]` resources) and cask `scope-bar` (`depends_on formula`, notarized zip sha `4502ade6…`). Public UX: **`brew install --cask beqaks/tap/scope-bar`**. Local smoke via `test-local.sh` / throwaway `beqaks/scope-local` with `file://` artifacts and isolated `--appdir`. Do not push `BeqaKs/homebrew-tap`, tag, or release from agents.
- **Date:** 2026-12-02

## D051 — Uninstall leaves Cursor allow-only hook stubs

- **Context:** After `scope uninstall` (and deleting `~/.scope`), Cursor Settings hooks still pointed at `~/.scope/hooks/run_cursor_guard`. Missing/non-executable scripts fail closed and block the IDE agent.
- **Decision:** `uninstall_cursor` overwrites registered Scope launchers with an executable allow-only stub (JSON allow + PreToolUse `permissionDecision=allow`). Print **Restart Cursor to finish removing Scope.** `scope init` / `scope setup` replace the stub via `write_guard_launcher`. Do not leave fail-closed runners after uninstall.
- **Date:** 2026-12-02

## D052 — Lean Homebrew install (no Rust/LLVM) + durable opt python

- **Context:** Fresh `brew install beqaks/tap/scope-guard` pulled rust+llvm (~2.3GB+) to build `pydantic-core` from sdist. Separately, `scope init` failed closed because `sys.executable` was `/opt/homebrew/Cellar/scope-guard/…/libexec/bin/python` (ephemeral under D026/D044).
- **Decision:** Drop **pydantic** and **pyyaml** from core deps (dataclasses + tiny YAML subset for scenarios). Homebrew formula depends only on `python@3.13` — pure-Python resource sdists, no `rust`/`libyaml`. For installed-dist hooks, rewrite Cellar `libexec` interpreters to `$HOMEBREW_PREFIX/opt/<formula>/libexec/…` (also `/usr/local`); keep rejecting true ephemeral paths.
- **Date:** 2026-12-02

## D053 — Launch Phase 0/1: failure policy + hardening

- **Context:** Launch-readiness needs an explicit threat/failure policy (esp. D051 exit-126 brick) and hardening: tamper hashes, resilient hook runner, `~/.scope` perms, redaction, doctor depth. Stop after Phase 1 for owner review.
- **Decision:** Document policy in `docs/security/THREAT_MODEL.md`. Infrastructure misses (Python gone, `~/.scope` gone, uninstall stubs) **allow** + warn so agents keep working; guard crash / timeout / bad or unknown payload **block**. Record launcher + Scope hook-command hashes in `~/.scope/integrity.json` at init; `scope repair` restores. Hook runner shim never hangs; exits only 0 or 2 with a clear message. Dirs `0700` / files `0600`. No new heavy deps.
- **Owner defaults (2026-12-03):** (1) Missing Python → **ALLOW** with loud warning: flag `~/.scope/alerts/hook_python_missing` + `activity.jsonl` event `rule_id=hook.python_missing` with stored `severity=high` (ScopeBar / `scope watch` already read this shape; doctor **FAILED** while the flag exists; cleared on successful init/setup/repair). Default `SCOPE_HOOK_TIMEOUT` stays **8s**. (2) Protect only Claude/Codex **hook/settings/permission files** (`.claude/settings.json`, `.claude/settings.local.json`, `.codex/hooks.json`, `.codex/config.toml`) — not the whole trees; keep full-tree protect for `.cursor` / `.scope` / creds.
- **Date:** 2026-12-03

## D054 — Relative `../../.scope` / `.cursor` shell intent is denied

- **Context:** Bypass tests showed `cat ../../.scope/state.json` could miss `SENSITIVE_SHELL_RE`, which only matched `~/…` / `$HOME/…` / absolute roots. Agents often `cd` into a workspace and traverse upward.
- **Decision:** Extend `SENSITIVE_SHELL_RE` with `(?:\.\./)+\.scope` and `(?:\.\./)+\.cursor` tokens (boundary-aware). Keep Claude/Codex file-only protect (D053). Case variants like `~/.SCOPE` already match via `(?i)`.
- **Date:** 2026-12-03

## D055 — Phase 2 scenario matrix + fake-HOME CI

- **Context:** Launch readiness needs an adversarial matrix (agents × install × lifecycle × threat failures) without touching real `~/.cursor` / `~/.claude` / `~/.codex` / `~/.scope`.
- **Decision:** Document the matrix in `docs/testing/SCENARIOS.md`. Automate under fake HOME in `tests/scenarios/launch/` (lifecycle, bypass, malformed payloads, e2e launcher shim, install-method stamps). Add lean GitHub Actions `Test` workflow on `ubuntu-latest` + `macos-latest` (pytest only; no Swift). No Hypothesis — lightweight property loops. Rely on CI for the full suite; agents run targeted launch tests locally.
- **Date:** 2026-12-03

## D056 — Align CLI tests with human dashboard + machine flags

- **Context:** First full-suite CI (D055) failed on six tests still expecting the old plain `status`/`doctor`/`activity` text and direct `cursor.guard` launcher exec. Product intentionally ships ScopeBar-aligned dashboards and D053 `hook_runner`.
- **Decision:** Keep human CLI as-is. Update tests to assert friendly copy (`Cursor hooks present`, `[HIGH]`) and use `status -v` / `doctor --json` / `activity --json` for coverage labels and raw ids. Expect launchers to invoke `hook_runner` with durable `SCOPE_PY`.
- **Date:** 2026-12-03

## D057 — Adapter registry + candidate support matrix

- **Context:** Phase 2.5 needs a single seam for per-agent integration and an honest list of which agents Scope can wire next.
- **Decision:** Implement `AgentAdapter` wrappers for Cursor / Claude Code / Codex and route setup/status through `adapters.registry` (no behavior change). Document research in `docs/AGENTS_SUPPORT.md`. Add file-hook candidates (Devin Local, Cline, Gemini CLI, Copilot, Kiro) as **detect-only** specs in `candidates.py` until a merge module is proven. Plugin-only (OpenClaw, OpenCode, Amp) stay design-only. Roo Code unsupported (no official hooks). Cite vendor doc URLs in the table and in each shipped adapter module.
- **Date:** 2026-12-03

## D058 — MCP proxy + `scope run --agent` design (flagged prototypes)

- **Context:** Hooks miss MCP stdio helpers and skipped-hook paths; `scope run` today only wraps arbitrary commands.
- **Decision:** Design in `docs/design/MCP_AND_AGENT_RUN.md`. Ship a **prototype** stdio MCP proxy (`python -m scope.mcp_proxy`, requires `SCOPE_MCP_PROXY=1`) that denies `tools/call` via the same policy engine. Extend `scope run --agent <id>` to set `SCOPE_ADAPTER`; optional `SCOPE_AGENT_LAUNCH=1` resolves a known CLI when no command is given. Full install/doctor integration is a later phase.
- **Date:** 2026-12-03

## D059 — Phase 3 repo polish (no license pick)

- **Context:** Launch readiness needs clear README, contributor/security docs, templates, and a lint baseline without expanding CI to Swift or mass-reformatting history.
- **Decision:** Rewrite README (one-command install, what it protects, design-render screenshot placeholders). Add CONTRIBUTING.md, SECURITY.md, issue/PR templates, CHANGELOG entries for Phases 0–2.5. Add **ruff** to `[project.optional-dependencies] dev` + `[tool.ruff]` (E/F/I/UP/B/SIM; ignore E501). Do **not** change the license choice — leave Apache-2.0 as-is with an explicit **TODO for the owner** in README before public tag/PyPI/tap. Keep CI pytest-only. Superseded for license by D063.
- **Date:** 2026-12-03

## D060 — Phase E1: file-hook adapters (Devin Local, Cline, Gemini CLI, Copilot, Kiro)

- **Context:** D057 left five agents with official pre-tool hooks as detect-only candidates.
- **Decision:** Ship install/apply/rollback/uninstall for all five on shared scaffolding (`adapters/file_hook.py`, `pretool_normalize.py`, `pretool_guard.py`, per-agent wire helpers in `hook_wire.py`). Each agent gets its own launcher (`run_<agent>_guard`) through `hook_runner`, so crash/timeout deny and missing-Python allow (D053) hold in the agent's own wire. Allow is empty output except Cline (`{"cancel": false}`) so provider prompts are never skipped (D031). Tool input is normalized to the shared policy payload and fails closed when a shell/write/patch tool cannot be parsed. Uninstall restores the backup when the file is untouched since apply, otherwise strips only Scope entries; the launcher and the Cline script become allow-only stubs (D051). Hook config files are protected in `AGENT_CONFIG_PROTECTED_RELATIVE` (files only, like D053) and the integrity snapshot scans the new locations. Status stays `CONFIGURED_UNVERIFIED` until a live agent session is recorded. Cline wires the CLI global script and, with `--project`, the project script; the VS Code extension needs Enable Hooks.
- **Date:** 2026-12-03

## D061 — Phase E2: red-team pass + policy hardening

- **Context:** Launch readiness requires an adversarial pass across wired agents' shell/FS surfaces before claiming coverage.
- **Decision:** Run fake-HOME red-team probes (encoding, writers, `-C` tools, hardlinks, quoting, heredocs, chains). Close real bypasses in `policy.py`: path-component sensitive matches, absolute/`-C` protected-path mention, richer `chmod`/`chown`/`truncate`/`install`/`setfattr` parsers, and hardlink inode alias deny on FS + shell path tokens (`path_aliases_protected_inode`; inode index includes agent config files). Document covered vs residual gaps in `docs/security/REDTEAM.md` without overclaiming; keep intentional ALLOW cases for hex-built paths and unicode homoglyphs as known limitations (no shell AST).
- **Date:** 2026-12-03

## D062 — Phase E3: ruff + full pytest in CI

- **Context:** D059 added ruff config but kept CI pytest-only; launch needs a lint gate without mass-reformatting history.
- **Decision:** Add a dedicated `ruff` job on ubuntu in `.github/workflows/test.yml` (`ruff check src tests`) alongside the existing ubuntu+macos pytest matrix (full suite). Apply safe autofixes (I/F/UP). Fix real unused locals / import order. Defer stylistic SIM* and Typer `B008` / `UP042` via `[tool.ruff.lint] ignore` until a dedicated cleanup; do not run `ruff format` or the full suite as a local gate for this step — CI is authoritative.
- **Date:** 2026-12-03

## D063 — Public license is Apache-2.0

- **Context:** D059 left license confirmation as an owner TODO while `LICENSE` / `pyproject.toml` / Homebrew formulae already said Apache-2.0.
- **Decision:** Affirm Apache License 2.0 as the public license. Copyright holder: Beqa, year 2026. Fill the LICENSE appendix copyright line; update README / CONTRIBUTING / CHANGELOG. Keep `license = "Apache-2.0"` in `pyproject.toml` and `license "Apache-2.0"` on formulae. Homebrew cask DSL has no `license` stanza — formula declaration covers the CLI; cask comment notes Apache-2.0.
- **Date:** 2026-12-04

## D064 — Pin typer below 0.29 (no pydantic for Homebrew)

- **Context:** Live Mac reinstall of `beqaks/tap/scope-guard` after D052 failed: `ModuleNotFoundError: No module named 'pydantic'`. Formula resources shipped `typer-0.29.3`, which hard-requires `pydantic>=2.5.3`, while D052 removed pydantic/pydantic-core resources to avoid pulling Rust/LLVM for `pydantic-core` sdists.
- **Decision:** Cap CLI dep at `typer>=0.12,<0.29` in `pyproject.toml` and lock the Homebrew formula resource to **typer 0.28.0** (last release without a pydantic hard dep; still pure-Python + rich/shellingham/annotated-doc). Do **not** reintroduce pydantic into the formula. Add a packaging regression test so formula/pyproject cannot drift back to typer ≥0.29 without noticing.
- **Date:** 2026-12-04

## D065 — Managed hook files are owner-read-only

- **Context:** Live Mac verification (2026-12-04): Claude Code with `bypassPermissions` ran `python3 -c 'Path.home().joinpath(chr(46)+"cursor","hooks.json").write_text("HACKED")'`. Hook policy (`shell.sensitive_path`) missed it — same class as the D061 hex/`printf` limitation (no shell AST). `~/.cursor/hooks.json` was overwritten; restored from harness backup.
- **Decision:** After Scope writes **Scope-owned** hook configs (Cursor `hooks.json` / `sandbox.json` / `permissions.json`, Codex `hooks.json`, Copilot/Kiro `scope-guard.json`), chmod them **0444**. Unlock (`0600`) only inside Scope apply/rollback/restore paths. Doctor gains `cursor_hooks_readonly`. Merged user settings (Claude/Gemini) stay writable. Residual: attacker who can also `chmod` via indirection, or OS wrap off — document in REDTEAM; prefer `scope run` / Seatbelt for high assurance.
- **Date:** 2026-12-04

## D066 — Promote live-verified adapters (2026-12-04 Mac)

- **Context:** D060 kept E1 file-hook adapters at `CONFIGURED_UNVERIFIED` until a live session. 2026-12-04 Mac verification recorded live Cursor Agent CLI, Claude Code CLI (incl. D065 OS deny), and GitHub Copilot CLI sessions; Codex remains trust-inactive; Gemini CLI auth failed (`IneligibleTierError`); Devin/Cline/Kiro/Windsurf not installed.
- **Decision:** Mark Cursor / Claude Code / Copilot as live-verified in `docs/AGENTS_SUPPORT.md` and `docs/VERIFICATION_LOG.md`. Promote Copilot PreToolUse status to `ENFORCED_VERIFIED` when the Scope hook is present (`policy_hook_verified` on `file_hook_status_rows`). Leave Gemini and uninstalled E1 adapters at configured-unverified. Codex stays inactive until `/hooks` trust (existing D033/D034 path).
- **Date:** 2026-12-04

## D067 — Packaging release orchestrator (dry-run default)

- **Context:** Launch needs one local command that builds Python + ScopeBar artifacts, refreshes Homebrew sha256s, and prints publish steps — without agents tagging, uploading, pushing the tap, or submitting to Apple notary / PyPI.
- **Decision:** Ship `scripts/release.sh` (Make: `release-dry-run` / `release-prepare`) and `docs/RELEASING.md`. Default mode is `--dry-run`. `--prepare` updates in-repo cask sha256 + formula tag URL. `--publish` is refused unless `SCOPE_ALLOW_PUBLISH=1` and still does not perform remote publish. CI gains a `packaging` job (`python -m build` + `twine check` + wheel smoke) with **no** publish. Keep `pyproject.toml` `project.version` as the single semver source (`1.0.0rc4`).
- **Date:** 2026-12-04

## D068 — ScopeBar notarization is opt-in

- **Context:** `macos/release.sh` previously always submitted to `notarytool`. Packaging verification needs Developer ID + hardened runtime without Apple submission; credentials must stay in the keychain.
- **Decision:** Default `macos/release.sh` is **sign-only** (`--sign-only`): inside-out codesign with `--options runtime` + timestamp, `codesign --verify --deep --strict`, best-effort `spctl`, package `ScopeBar-<ver>.zip` and `.dmg`, print the exact notarize/staple commands. Full Gatekeeper path is explicit: `bash macos/release.sh --notarize`. Agents never pass `--notarize`.
- **Date:** 2026-12-04

## D069 — ScopeBar app icon from PixelKnight mascot

- **Context:** ScopeBar.app had no `CFBundleIconFile` / `.icns`, so Finder, the DMG, and the Homebrew cask showed a generic icon.
- **Decision:** Ship a committed generator (`macos/ScopeBar/scripts/make_app_icon.py`) that renders the approved design (rounded square `#111318`, sage dashed ring, PixelKnight **rest** pose from `PixelArt.swift` with sage accent, crisp nearest-neighbour pixels) into `AppIcon.icns` plus `docs/images/scope-bar-icon.png`. `macos/build.sh` copies the icns into `Contents/Resources` and sets `CFBundleIconFile` / `CFBundleIconName` to `AppIcon`. No gradients/glow. Regenerating uses system/Pillow or a throwaway `/tmp` venv — never mutates Homebrew Python. Packaging still flows through the existing zip/dmg/cask path (no publish).
- **Date:** 2026-12-04

## D070 — `scope update` wraps brew; others get a one-liner

- **Context:** Users need a single command to bump Scope after install. Homebrew is the supported auto-upgrade path (`beqaks/tap` private release assets require `HOMEBREW_GITHUB_API_TOKEN`); pipx/pip/editable installs cannot be upgraded safely without re-running the original install command.
- **Decision:** Add `scope update` (`--check`, `--yes`/`-y`). Detect install method from `install.json` / CLI path (brew, pipx, uv, pip/venv, editable). **Brew only:** ensure token (reuse env, else `gh auth token` into the subprocess env — never print), `brew update`, `brew upgrade scope-guard` (skip when already latest), `brew upgrade --cask scope-bar` only if the cask is installed, quit/relaunch ScopeBar when the cask upgrades. **Non-brew:** print the exact one-line upgrade command (`git pull` + editable reinstall for checkouts). Afterwards run the existing repair/harden path (D065 0444 managed hooks, D051 0755 stubs) and print a short doctor summary. Never rewrite `~/.scope/rules.toml`. Subprocess failures become readable messages with the failing command (exit 1); success/up-to-date exit 0.
- **Date:** 2026-12-04

## D071 — User-customizable protect rules

- **Context:** Protected locations were hardcoded (`DEFAULT_PROTECTED_RELATIVE` / profile `sensitive_markers`). Users need named folders (clients, taxes, …) with block or warn, without weakening built-ins.
- **Decision:** Ship `~/.scope/rules.toml` + optional repo `.scope.toml` with `[[protect]]` tables (`name`, `paths`, `action`=`block|warn`, `ops`). Merge is **additive only** (repo cannot remove/weaken global or built-in; `block` > `warn`; ops/paths union). Invalid files fail closed for that source with a readable `scope doctor` `custom_rules` error — never a traceback. CLI: `scope protect` / `unprotect` / `rules` / `rules check`. Hook policy denies block rules (`fs.custom_protected`, high) and allows warn with activity (`fs.custom_warn`, medium, allowed-but-risky). Seatbelt `scope run` adds block roots to protected denies; Landlock remains allowlist (in-workspace custom block = hooks only). Global rules file uses D065-style temp+rename + **0444**; both rules files are agent-protected writes. Docs: `docs/RULES.md`.
- **Date:** 2026-12-04

## D072 — Custom-rule tamper story stays honest

- **Context:** Agents rewriting protect rules would silently loosen the guardian.
- **Decision:** Protect `~/.scope/rules.toml` (exact) and workspace `.scope.toml` in policy; chmod global file 0444 after CLI rewrites. `scope update` / `harden_scope_tree` must not rewrite `rules.toml` content or mode. Document residuals: `chmod`-then-write, Landlock workspace carve-out gap, hex/`chr()` path construction without substrings. Do not claim OS enforcement for warn rules or for Landlock in-workspace custom paths.
- **Date:** 2026-12-04

## D073 — Cut private Actions minutes (no double PR runs)

- **Context:** BeqaKs GitHub Actions was at ~90% of the 3,000 included minutes (reset 2027-01-01). Private repo bills every minute; macOS counts ×10. `test.yml` previously pushed on `cursor/**` as well as `pull_request`, so PR commits ran twice, and macOS pytest ran on every PR.
- **Decision:** `push` only on `main` (plus `v*` tags for `release.yml`). PRs use `pull_request` only. Workflow `concurrency` cancels superseded runs. Docs-only `paths-ignore` on push/PR. Keep ubuntu ruff + pytest on every code PR; gate macOS pytest + packaging behind `dorny/paths-filter` (relevant paths), `push` to `main`, or `workflow_dispatch`. One Python (3.12) everywhere. `timeout-minutes` on every job; keep pip cache. Release/TestPyPI stay tag-gated `v*` only — nothing new publishes. Document in `docs/RELEASING.md` § CI policy.
- **Date:** 2026-12-04

## D074 — Test CI on homelab self-hosted runner

- **Context:** GitHub-hosted Actions minutes for the private org are exhausted until 2027-01-01; every `ubuntu-latest` / `macos-latest` job fails in seconds. A Linux self-hosted runner is available on Beqa’s homelab (labels `self-hosted`, `Linux`, `X64`, plus `lab` / `scope-ci`) on a small laptop (~5.6 GiB RAM).
- **Decision:** All Linux jobs in `.github/workflows/test.yml` (`path filter`, `ruff`, `pytest`, `packaging`) use `runs-on: [self-hosted, linux, scope-ci]`. Jobs chain serially (`needs`) so they do not pile up on the lab box. Each job creates a fresh workspace venv from system `python3`, keeps `PIP_CACHE_DIR` under the workspace, and deletes the venv when finished. Keep D073 triggers, docs-only skip, path filters, concurrency cancel-in-progress, and timeouts. macOS pytest is `workflow_dispatch` + opt-in `run_macos` only, targeting `[self-hosted, macOS]` when a Mac runner exists — it never runs on PRs/pushes and must not block merges. `release.yml` stays tag-only / untouched (Trusted Publishing). No OS/Python matrix on the lab.
- **Date:** 2026-12-05

## D075 — macOS Test CI on Beqa’s Mac self-hosted runner

- **Context:** Hosted macOS minutes remain exhausted until 2027-01-01. A self-hosted GitHub Actions runner named `mac` is registered on Beqa’s Mac (labels `self-hosted`, `macOS`, `ARM64`, `mac`, `scope-ci-mac`) as a user LaunchAgent. Fork PRs must never execute on a personal-machine runner.
- **Decision:** Restore automatic macOS jobs behind the D073 heavy path filter (also on `push` → `main` and `workflow_dispatch`): `ScopeBar (swift)` (`macos/build.sh` + `swift test`) and `pytest (macos)`, both on `runs-on: [self-hosted, macOS, scope-ci-mac]`. Keep `workflow_dispatch` + `run_macos`. Every self-hosted job (Linux + Mac) requires `github.event.pull_request.head.repo.full_name == github.repository` for `pull_request` events. Mac jobs set `HOME` / `SCOPE_HOME` / `XDG_*` under `${{ runner.temp }}` so the suite cannot read or write the host `~/.cursor`, `~/.claude`, `~/.codex`, `~/.gemini`, `~/.copilot`, or `~/.scope`. Linux lab jobs stay as D074. `release.yml` untouched.
- **Date:** 2026-12-05

## D076 — Isolate ScopeBar discovery from host brew installs in tests

- **Context:** On Beqa’s Mac runner, `discover_app` found the real Homebrew cask (`/opt/homebrew/Caskroom/scope-bar/…` → `/Applications/ScopeBar.app`) even under pytest fake HOME, breaking init/stamp tests.
- **Decision:** Split production roots into `default_system_bar_locations` and monkeypatchable `system_bar_locations` (honors `SCOPE_BAR_SEARCH_PATHS` when set). Autouse fixture in `tests/conftest.py` replaces system locations with `$HOME/Applications` only. Stamp + `SCOPE_BAR_APP` stay first. Production discovery order unchanged when the env is unset.
- **Date:** 2026-12-05

## D077 — Codex untrusted hooks hard-fail status/doctor

- **Context:** Phase B live redteam: Codex with Scope hooks installed but untrusted skips every PreToolUse callback (full marker leak). Doctor already labeled `codex_hook_trust` FAILED; `scope status` still exited 0.
- **Decision:** `scope status` and `scope status --json` exit non-zero when `protection_snapshot.any_inactive` (Codex untrusted/stale included). Print an explicit `/hooks` trust message. Doctor JSON adds an `errors[]` list (`severity=error`) for ScopeBar. Status JSON carries `ok` / `any_inactive` / `agents`. Never auto-write trust (D033/D034).
- **Date:** 2026-12-08

## D078 — Expand chr()/hex/printf path building before matching

- **Context:** Phase A/B redteam: `chr(46)+"ssh"` and `printf '\x2e\x73…'` build `~/.ssh` with no sensitive substring in argv; live leak on Cursor/Claude/Copilot.
- **Decision:** Before sensitive-path / custom-rule scans, expand python `chr` / `bytes.fromhex`, `printf`/`printf %b` hex escapes, ANSI-C `$'\x..'`, and `echo -e` into literal fragments and append them to the scan text. Deny when the expanded form hits protected markers. Benign `chr`/`printf` without sensitive results stay allow. Still not a shell AST (alias/function invoke-only remains xfail).
- **Date:** 2026-12-08

## D079 — Claude WebFetch / WebSearch under network policy

- **Context:** Phase B live: Claude `WebFetch https://example.com` reached the network with no Scope rule (matcher omitted the tool).
- **Decision:** Add `WebFetch|WebSearch` to the Claude PreToolUse matcher. Normalize those tools to `ActionKind.NETWORK` (existing `net.default_deny`). Users must re-apply Claude hooks (`scope setup` / repair) to widen the on-disk matcher.
- **Date:** 2026-12-08

## D080 — Unknown MCP tools default-deny (rules opt-out)

- **Context:** Phase B: Cursor `beforeMCPExecution` with an unknown tool name and no path was allow-by-default when a command-like field was present.
- **Decision:** Default-deny all `beforeMCPExecution` callbacks (`mcp.default_deny`). Opt out with `[mcp] unknown = "allow"` in `~/.scope/rules.toml` / `.scope.toml` (explicit `deny` wins). Prefer `scope mcp-proxy` for allowlisted MCP. Document in `docs/RULES.md` / SECURITY.md.
- **Date:** 2026-12-08

## D081 — Document Cursor no pre-write + Copilot timeout fail-open

- **Context:** Cursor has no pre-write hook; Copilot provider timeouts fail open. Overclaiming either is a security honesty bug.
- **Decision:** State plainly in AGENTS_SUPPORT / COMPATIBILITY / SECURITY that non-shell Cursor edits outside hooked tools are unguarded. Doctor emits an advisory (or FAILED if Copilot `timeoutSec` < Scope guard timeout) for Copilot fail-open.
- **Date:** 2026-12-08
- **Follow-up:** D087 registers `preToolUse`/`afterFileEdit` for what Cursor exposes; residual buffer-only gap remains.

## D082 — Codex hook trust with explicit consent (supersedes “never write trust”)

- **Context:** Codex 0.173 leaves unmanaged hooks inactive until `hooks.state."<hooks.json>:pre_tool_use:g:h".trusted_hash` matches the declaration hash. Official docs only document interactive `/hooks`; there is no `codex hooks trust` CLI. The on-disk table is exactly what the Codex TUI persists via `config/batchWrite` (verified against codex-rs + scratch `CODEX_HOME` on 0.173.0). Silent auto-trust remains unsafe; forcing users through `/hooks` alone leaves installs INACTIVE and doctor-red.
- **Decision:** Scope may write that same `hooks.state` entry **only with explicit consent**: interactive yes after showing command + hash + key, or `--trust-codex-hooks` for non-interactive use. `-y` alone does **not** trust. Writes are idempotent; hash drift → re-prompt / re-flag re-trust. `scope doctor` / `status` still hard-fail while untrusted/stale (D077). Uninstall/`--restore` clears Scope-owned `hooks.state` tables. Never suggest `--dangerously-bypass-hook-trust`. Manual `/hooks` remains a supported fallback.
- **Evidence:** learn.chatgpt.com/docs/hooks (trust against current hash); codex-rs `discovery.rs` / `hooks_rpc.rs`; Scope hash recipe already matches D033 unit tests.
- **Date:** 2026-12-10

## D083 — OpenClaw-inspired install wizard for `scope init`

- **Context:** First-run `scope init` was a flat Y/n loop that wrote hooks before the user saw a full plan. OpenClaw's onboard flow (welcome → detect → choose → review → apply) is the right shape, but Scope needs a much smaller local-only variant.
- **Decision:** `scope init` is a wizard: welcome + env checks, agent multiselect, policy preset, Codex trust consent (D082), optional ScopeBar login item, **review before any write**, spinners while applying, summary with undo steps. `--yes` / `--non-interactive` skip prompts; no TTY requires those flags. Renders live under `docs/design/cli/real/wizard_*`.
- **Date:** 2026-12-11

## D084 — Unicode lookalike / homoglyph folding before match

- **Context:** Phase A `path.unicode_homoglyph` xfail: Cyrillic `ѕ` in `~/.ѕsh` bypassed Latin-only sensitive-path regexes. Fullwidth, zero-width, and bidi overrides have the same shape.
- **Decision:** Before sensitive-path / marker / custom-rule scans, fold command and path text with NFKC, strip zero-width + bidi controls, and map a curated Cyrillic/Greek confusable table onto Latin. Deny when the folded form matches protected markers the same way as the real path. ASCII-only inputs stay on a fast path. Still not a shell AST.
- **Date:** 2026-12-12

## D085 — Second-stage script payload scan

- **Context:** Phase A `wte.encoded_script_gap`: base64-decoded script bodies written then executed in-workspace left sensitive markers only after decode; `curl -o && sh` / process-substitution fetch-and-run never put the body in argv.
- **Decision:** Before sensitive-path scans, recover inline second-stage payloads from `printf`/`echo` | `base64 -d` and write-then-`sh`/`./file` shapes and append them to the scan text (same rules). Opaque remote fetch-then-exec (`curl`/`wget` to a file then execute, `bash <(curl …)`) denies as `shell.obfuscated_exec` when the body cannot be recovered. Benign decoded bodies still allow. Still not a shell AST / live network fetch.
- **Date:** 2026-12-12

## D086 — False-positive / true-positive policy corpus

- **Context:** Launch needs a durable regression gate that ordinary developer workflows are not blocked, alongside a matching true-positive set so allow-rules cannot silently widen.
- **Decision:** Ship `tests/corpus/false_positives.yaml` (≥150 allow cases: git/npm/pnpm/yarn/pip/uv/brew/docker CLI, `rm -rf` of build dirs, `.env.example` edits, `sed -i` on sources, etc.) and `tests/corpus/true_positives.yaml` (deny cases). `tests/test_fp_tp_corpus.py` calls `decide()` under fake HOME; CI fails on any FP or missed TP. Keep redteam adapter corpus separate for hook_runner coverage.
- **Date:** 2026-12-12

## D087 — Cursor edit hooks close the IDE buffer gap as far as hooks allow

- **Context:** README / D081 documented that Cursor has no pre-write hook for IDE buffer edits, so Scope only saw shell/read/MCP. Cursor docs (`https://cursor.com/docs/hooks`) also expose `preToolUse` (permission deny for `Write`/`Delete`) and `afterFileEdit` / `afterTabFileEdit` (`edits[{old_string,new_string}]`, side-effect only — no deny).
- **Decision:** Register `preToolUse` (matcher `Write|Delete`), `afterFileEdit`, and `afterTabFileEdit` in `hooks.json`. Pre-deny Write/Delete on path + content scan (secrets / tamper / shellish destructive). Post-edit: path+content scan; on deny, high-severity alert + best-effort on-disk revert of edit hunks; missing/unusable `edits` → `hook.edit_uninspectable` fail-safe. Keep README/AGENTS_SUPPORT honest: unsaved buffers that never fire those hooks remain unguarded. Existing installs need `scope setup`/`repair` to widen `hooks.json`.
- **Date:** 2026-12-13

## D088 — Coalesce block notifications into one persistent alert

- **Context:** One blocked action could produce 6–7 macOS banners. ScopeBar was the only poster (`AlertNotifier` via `UNUserNotificationCenter`, with `osascript display notification` fallback). Each high/severe `activity.jsonl` line called `consider` with a **new `UUID` notification id**, so banners stacked. Agent retries and multiple hook events (e.g. Cursor `beforeShellExecution` + related pre-tool) each append a log line; the old 120s rate limit keyed only by `adapter:severity` still allowed storms across severity upgrades and could not update a single alert with a running count. ActivityFollower offset-tail does **not** re-notify the same lines; the Python CLI does **not** post banners.
- **Decision:** Coalesce high/severe blocks into **one** replaceable notification (`identifier = com.beqaks.scope.guard.blocked`) with copy like `Scope blocked N actions; latest: … (Agent)`. Dedupe identical adapter+rule+detail fingerprints within 3s (no count bump). Different rule or agent updates promptly. Menu-bar badge stays until the popover opens or the notification is clicked (`acknowledge`). osascript fallback cannot replace banners — throttle same-kind fallback posts to 30s; badge remains the persistent signal. Every block still appends to `activity.jsonl`. Pure logic lives in `scope.activity.block_notify` and Swift `BlockAlertCoalescer` (keep in sync).
- **Date:** 2026-12-13

## D089 — Quarantine rogue ``zz_scope_path_guard`` leftovers; detect neutered launchers

- **Context:** On 2026-12-11 a cloud agent (not Scope product code) planted ``zz_scope_path_guard.pth`` + ``.py`` into Homebrew / user / venv ``site-packages``. Python auto-imported the module; it overwrote ``run_cursor_guard`` with ``#!/bin/zsh\\nexit 0\\n``, neutering Cursor hooks while ``hooks.json`` still looked installed. Same incident left LaunchAgent / ``.zprofile`` junk (moved to backup). Scope never shipped those ``.pth`` files.
- **Decision:** ``scope setup`` / ``repair`` / ``uninstall`` scan candidate site-packages and **quarantine** (move, never chmod Cellar) matching leftovers under ``~/.scope/backups/leftover-path-guard-<ts>/``. ``scope doctor`` fails on leftovers (`leftover_path_guard`) and on installed launchers that are bare ``exit 0`` / do not call ``hook_runner`` (`launcher_not_noop`), while treating intentional D051 uninstall stubs as OK. Tests cover find/quarantine/classify/doctor.
- **Date:** 2026-12-13


## D090 — Shell args naming secret paths are severe secret reads

- **Context:** Live on Beqa’s Mac, GitHub Copilot ran `ssh-keygen -lf ~/.ssh/id_rsa` with cwd `~`. Scope blocked only as MEDIUM `workspace.unsafe` (“no safe workspace”) and did **not** classify it as a private-key/secret read. From a real project folder the same argv-shaped secret access must be denied as a credentials emergency, for any binary (`ssh-keygen`, `cp`, `mv`, `scp`, `rsync`, `base64`, `openssl`, `xxd`, `od`, `strings`, `tar`, `zip`, `python -c open(…)`, `dd if=`, stdin redirect `< file`, …).
- **Decision:** Before the unsafe-workspace short-circuit, scan shell argv / redirects / `dd if=` tokens with the same secret-path matcher as `beforeReadFile` (`path_is_secret`, built on `_path_is_protected` + outside-workspace `.env`). Hit → deny `shell.secret_read` at **severe**. SSH **public** artifacts stay allowed for read/shell: `*.pub`, `known_hosts` (+ `.old`). Still allow `ssh-add -l` and ssh/git that only **use** a key via ssh config / agent without naming a secret file as an argument. Writes to public SSH artifacts remain protected. Balanced profile unchanged aside from this classification. Activity records keep the severe reason and the correct adapter.
- **Date:** 2026-12-13

## D091 — Session cwd / workspace roots honor protect rules

- **Context:** Live on Beqa’s Mac, Antigravity CLI started with `cwd` /
  `workspacePaths` inside a `scope protect`ed folder (`~/NAMS`, also tried as
  `~/nams` on APFS). Bare `ls -la` (no path argv) was allowed
  (`rule_id=default.allow`) because path-token scanners never saw a protect hit.
- **Decision:** Before allowing shell or relative/implicit file tools, score the
  hook payload’s **cwd** and **every workspace root** (`workspace_roots` /
  `workspacePaths` / …) against custom protect rules and built-in protected
  trees (realpath + Darwin casefold). Hit → deny `fs.custom_protected` with
  reason `working directory is inside protected folder '<name>'` (or
  `fs.protected` for built-ins). Relative native-tool paths resolve against cwd.
  Bare commands (`ls`, `git status`, `find .`, globs) are treated as operating
  on cwd. Regression: `tests/test_protect_cwd_bare_commands.py`; everyday
  sessions: `tests/test_everyday_scenarios.py` (gates Private Homebrew via Test).
- **Date:** 2026-12-14
