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
- **Date:** 2026-12-01
