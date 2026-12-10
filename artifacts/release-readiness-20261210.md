# Scope release-readiness — 2026-12-10 (Beqa Mac)

**main tip:** `8e083c3` (`1.0.0rc3`)  
**Backup:** `~/scope-backup-20261210T141334Z-release-readiness/`  
**Constraints honored:** no public tags/releases/tap/PyPI; no Cursor Application Support touches; no Homebrew/Python chmod; deletes only under build dirs; no emails; fake HOME for tests except activity.jsonl read-only check.

## 1. Notarization

| Field | Value |
| --- | --- |
| Submission ID | `6945bf2b-537e-4976-b846-2d989962c092` |
| Status | **Accepted** (In Progress → Accepted in ~31s) |
| Profile | `scope-notary` (keychain; credentials not printed) |
| Identity | `Developer ID Application: Beqa (TEAMID)` |
| Team | `TEAMID` |
| Staple | worked |
| Zip sha256 | `5ef70d95d261f0cb4e1bada90dcc90060a610ccba743c124d44702b7b35161ce` |
| Dmg sha256 | `4a3e1aa83050cc1b780722d650bd2f10ad65b08602801935fc8675bc7dbcfd78` |
| Preserved copy | `artifacts/notarized-20261210/` |

### spctl / stapler

```
spctl -a -vv macos/dist/ScopeBar.app
  accepted
  source=Notarized Developer ID
  origin=Developer ID Application: Beqa (TEAMID)

xcrun stapler validate macos/dist/ScopeBar.app
  The validate action worked!
```

## 2. Hands-on ScopeBar + resources (fake HOME)

Fake root: `/tmp/scope-release-readiness-fake-home`  
Activity log: ~50k lines (~8.9 MiB), then +2k burst append.

### Behavior

- ScopeBar launched under `SCOPE_HOME` fake tree; stayed alive; `lsof` showed the activity log held open.
- Appended allow / high-deny / severe-deny events.
- **Alert confirmed:** macOS notification `Scope Guard — severe` with `cursor: shell.destructive — menu probe` (screenshot `artifacts/scopebar-menubar.png`).
- Accessibility dump of menu-bar extras was unavailable (`NSUIElement`); status inferred from process + notification + log follow.

### CPU / RSS (remeasure with PTY for `scope watch`)

| Phase | Process | CPU avg | CPU max | RSS avg | RSS max |
| --- | --- | --- | --- | --- | --- |
| Idle on 50k log | ScopeBar | 1.48% | 2.5% | 110.7 MiB | 111.3 MiB |
| Idle on 50k log | scope watch | 17.4%* | 99.4%* | 65.0 MiB | 127.6 MiB |
| During +2k append | ScopeBar | 1.06% | 2.1% | 100.5 MiB | 109.7 MiB |
| During +2k append | scope watch | 0.0% | 0.0% | 54.7 MiB | 56.1 MiB |

\*Watch max CPU is startup ingest of the preloaded 50k file; settles near idle afterward.

## 3. Real `activity.jsonl` leftover test lines (read-only)

- Path exists; **1290+** total lines at check time.
- **Classic Dec-4 canaries** (`scope-protected-test` / `scope-warn-test` / `Verify block|warn`): **0**
- **Answer:** does **not** still contain the earlier **13 leftover test lines**.
- Incidental mentions of `rules-verify` / `scope-rules-venv` paths remain in a handful of historical allow/deny rows (not the canary set); left untouched.

## 4. `scripts/release.sh --dry-run`

Completed successfully for builds/smoke/`brew style`.

| Check | Result |
| --- | --- |
| sdist/wheel + twine | PASS |
| Fresh-venv smoke (`scope --help` / version / doctor) | PASS |
| ScopeBar Developer ID sign-only | PASS (note: re-signed; notarized artifacts restored afterward) |
| `brew style` | PASS (0 offenses) |
| `brew audit --strict --new` | **FAIL** — `HOMEBREW_GITHUB_API_TOKEN` unset in this shell (`ENV.fetch` in formula/cask URL) |

Dry-run would-set cask sha (sign-only zip): `728305e2…` — **not** the notarized zip. Notarized zip sha remains `5ef70d95…`.

### Blockers for public `1.0.0` / public `rc`

1. **Repo still private** — public homepage/source/cask URLs and “notability” brew audit items cannot clear until launch visibility change (out of scope here).
2. **No public `v*` tag / GitHub Release / TestPyPI|PyPI** — intentional; `brew-v*` private path only so far.
3. **Homebrew formula/cask require `HOMEBREW_GITHUB_API_TOKEN`** for private asset API URLs — fine for private tap, wrong shape for a public 1.0.0 (need ordinary release download URLs + refreshed shas).
4. **Private `brew-v1.0.0rc3` assets are older than main tip** — tagged 2026-12-05; main is `8e083c3` (watch TUI pass4). New notarized zip sha ≠ published asset `4f56bc1f…`.
5. **Public 1.0.0 still needs** CHANGELOG/version bump off `rc3`, public tap push, and Gatekeeper-clean public asset attach — not done (and not allowed in this run).
6. **Dry-run brew audit** cannot load formula/cask without the token in-env (operational gap for agent dry-runs; not a product bug).

CI on `main` @ `8e083c3`: **green** (ruff, pytest linux/mac, ScopeBar swift, packaging).

## 5. Private prerelease / tap update

**Skipped — not clearly safe.**

Notarized build is ready locally, but refreshing `brew-v1.0.0rc3` / `beqaks/tap` would require replacing GitHub release assets (new asset IDs), rewriting formula/cask URL ids + sha256s, and reconciling Python sdist hash drift (`e5a037f9…` published vs `1e840407…` dry-run rebuild) without cutting a new `brew-v*` tag. Doing that mid-run risks breaking private `brew install` for a token-authenticated tap. Recommend a dedicated private rc bump (`brew-v1.0.0rc4`) under human supervision.

## Artifacts

- `artifacts/notarize-20261210.log`
- `artifacts/notarized-20261210/` (stapled app + zip/dmg)
- `artifacts/hands-on-scopebar-report.json` / `watch-remeasure.json`
- `artifacts/scopebar-menubar.png` (severe alert toast)
- `artifacts/release-dry-run-20261210.log`
- `packaging/release-manifest-1.0.0rc3.txt`
