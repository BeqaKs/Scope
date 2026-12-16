# Releasing Scope Guard

**Single version source of truth:** `pyproject.toml` → `project.version`.  
CLI (`scope --version` / `scope version`), ScopeBar `CFBundleShortVersionString`, Homebrew cask `version`, and git tags must all match for a given release.

**Homebrew is automated** via `.github/workflows/private-homebrew-release.yml` (see below).  
**PyPI** is tag-gated on `v*` via `release.yml` (Trusted Publishing).

## Automatic Homebrew release

Every successful **Test** run on a **push to `main`** (non-docs paths) — plus **manual `workflow_dispatch`** — builds the next `1.0.0rcN` (prerelease) or an explicit stable version, publishes a GitHub Release, and bumps `BeqaKs/homebrew-tap`.

**Gate:** Homebrew starts only when Test concludes successfully. That
includes the full pytest suite on Linux and (on `push`→`main`) macOS — in
particular `tests/test_everyday_scenarios.py` and
`tests/test_protect_cwd_bare_commands.py` (D091: agents started inside a
`scope protect`ed folder must deny bare `ls` / relative tools). A failing
everyday-scenario case blocks the bump.

| Piece | Detail |
| --- | --- |
| Workflow | `Private Homebrew Release` (`.github/workflows/private-homebrew-release.yml`) |
| Triggers | `workflow_run` after Test succeeds on `push`→`main`; `workflow_dispatch` |
| Skip | Docs-only (Test `paths-ignore`); subject exactly `chore: brew <version> [brew-release]` on the triggering Test head **or** on `workflow_run` HEAD (`github.sha`, often the prior brew bump) — body mentions do not skip |
| Concurrency | Group `private-homebrew-release`, **no** cancel-in-progress (notarization must finish) |
| Version | Auto `1.0.0rcN` from existing `brew-v1.0.0rc*` tags (`scripts/next_brew_version.sh`); optional `force_version` on dispatch (`1.0.0` = stable) |
| Tag / release | `brew-v*` on `BeqaKs/Scope` (not `v*`, so `release.yml` / PyPI never runs). Stable `X.Y.Z` → **Latest** (non-prerelease) + public browser URLs; `rcN` → prerelease + API asset URLs |
| Assets | `scope_guard-*.tar.gz`, `scope_guard-*-py3-none-any.whl`, `ScopeBar-*.zip`, `ScopeBar-*.dmg` |
| Linux runner | `[self-hosted, linux, scope-ci]` — sdist/wheel, GitHub Release, tap bump |
| Mac runner | `[self-hosted, macOS, scope-ci-mac]` — `macos/release.sh --notarize` via login keychain |
| Tap | Updates formula/cask url + sha256 + version; pushes public `BeqaKs/homebrew-tap` (author/committer `91750923+BeqaKs@users.noreply.github.com`) |

Signing/notarization uses the Mac’s Developer ID identity and `notarytool` keychain profile (`scope-notary` by default, or repo variables `SCOPE_SIGN_IDENTITY` / `SCOPE_NOTARY_PROFILE`). Cert/notary credentials stay in the login keychain and are never printed.

**Mac keychain (one-time / CI):** non-interactive codesign needs the login keychain unlocked (or the codesign partition ACL). Prefer repo secret `SCOPE_KEYCHAIN_PASSWORD` (Mac login keychain password) so `macos/ci-prepare-keychain.sh` can unlock and run `set-key-partition-list`. Alternatively, once on the Mac:

```bash
security set-key-partition-list \
  -S apple-tool:,apple:,codesign: \
  -s -k "$LOGIN_PASSWORD" \
  ~/Library/Keychains/login.keychain-db
```

Tap push auth: prefer repo secret `HOMEBREW_TAP_TOKEN` (fine-grained PAT, Contents: Write on `homebrew-tap` only). On the lab self-hosted runner, if that secret is unset, the job falls back to host `gh` auth with `GITHUB_TOKEN`/`GH_TOKEN` unset so the workflow token does not shadow it.

### Manual trigger

```bash
gh workflow run "Private Homebrew Release" --repo BeqaKs/Scope
# next rc:
gh workflow run "Private Homebrew Release" --repo BeqaKs/Scope -f force_version=1.0.0rc10
# stable Latest release (public asset URLs):
gh workflow run "Private Homebrew Release" --repo BeqaKs/Scope -f force_version=1.0.0
```

### Upgrade on the Mac

```bash
brew update
brew upgrade beqaks/tap/scope-guard || brew reinstall beqaks/tap/scope-guard
brew upgrade --cask beqaks/tap/scope-bar || brew reinstall --cask beqaks/tap/scope-bar
scope --version
```

## CI policy (public-safe runners)

**Never let fork `pull_request` jobs reach self-hosted runners.**
**Never run the self-hosted Mac on any `pull_request`.**

| Event | Runners | What runs |
| --- | --- | --- |
| `pull_request` from a **fork** | **GitHub-hosted `ubuntu-latest` only** | `path filter` → `ruff` → `pytest`; packaging when heavy. No Mac. |
| `pull_request` from **this repo** | self-hosted Linux (`scope-ci`) | Same Linux jobs. **No Mac** (Mac stays off PRs). Docs-only paths skip the workflow. |
| `push` → `main` | self-hosted Linux + Mac (`scope-ci-mac`) | Linux Test + ScopeBar / macOS pytest (D074 / D075); then private Homebrew release if Test succeeded. |
| `workflow_dispatch` (Test) | self-hosted Linux + Mac | Linux on lab; macOS when `run_macos` (default on). Never hosted macOS. |
| `workflow_dispatch` (Private Homebrew Release) | self-hosted Linux + Mac | Full private brew build / sign / notarize / tap bump. |
| `push` tags `v*` | `ubuntu-latest` (`release.yml`) | Build + TestPyPI (`rc`) or PyPI (final). Tag-gated only. |

Every job has `timeout-minutes` and workflow `concurrency` cancels superseded runs on the same ref. Linux jobs use `actions/setup-python` + a fresh workspace venv and drop it afterward. Mac jobs isolate `HOME` / `SCOPE_HOME` / `XDG_*` under `${{ runner.temp }}`.

## One command (local prepare)

```bash
# Default: dry-run — build sdist/wheel, sign ScopeBar, print sha256s + checklist
bash scripts/release.sh --dry-run

# Or via Make:
make release-dry-run

# Write computed ScopeBar zip sha256 into packaging/homebrew/Casks/scope-bar.rb
bash scripts/release.sh --prepare
```

`--publish` is refused unless `SCOPE_ALLOW_PUBLISH=1`. Even then the script **does not** tag, upload, or push — it only finishes local builds and prints the human checklist.

## What the release script does

| Step | dry-run | prepare | publish (+ env) |
| --- | --- | --- | --- |
| `python -m build` + `twine check` | yes | yes | yes |
| Fresh venv wheel smoke (`scope --help`, `scope doctor` with fake `HOME`) | yes | yes | yes |
| `macos/release.sh --sign-only` (Developer ID, hardened runtime, zip+dmg) | yes (macOS) | yes | yes |
| Update in-repo cask `sha256` / formula tag URL | no | yes | yes |
| `brew style` + `brew audit --strict --new` on a throwaway tap | yes | yes | yes |
| Git tag / GH Release / tap push / PyPI / notary | **never** | **never** | **never** (checklist only) |

## Publish checklist

### Homebrew (default)

Prefer the automatic workflow above. Local dry-run/prepare remain for debugging:

1. `bash scripts/release.sh --dry-run` on a Mac (optional).
2. Merge to `main` (auto next `rcN`) or `gh workflow run … -f force_version=1.0.0` for stable.
3. Confirm the GitHub Release + tap commit; then `brew upgrade` as above.

### PyPI

1. CI green on `main` with the intended `pyproject.toml` version.
2. Cut tag `v*` (not `brew-v*`) — `rc` → TestPyPI; final → PyPI.
3. Tag push runs `.github/workflows/release.yml` via Trusted Publishing.

## ScopeBar signing

| Mode | Command | Notary |
| --- | --- | --- |
| Default / packaging | `bash macos/release.sh` or `--sign-only` | **Does not submit** |
| Full Gatekeeper | `SCOPE_SIGN_IDENTITY=… SCOPE_NOTARY_PROFILE=… bash macos/release.sh --notarize` | Submits via local notarytool keychain profile |

Set `SCOPE_SIGN_IDENTITY` / `SCOPE_NOTARY_PROFILE` from the signing Mac only —
do not commit Team IDs or profile names. Verify:

```bash
codesign --verify --deep --strict --verbose=2 macos/dist/ScopeBar.app
spctl -a -vvv -t exec macos/dist/ScopeBar.app
```

`spctl` acceptance with `source=Notarized Developer ID` requires staple after notarization. Sign-only builds may show `Unnotarized Developer ID` — expected.

Exact notarize commands (also printed by `--sign-only`):

```bash
ditto -c -k --keepParent macos/dist/ScopeBar.app macos/dist/ScopeBar-submit.zip
xcrun notarytool submit macos/dist/ScopeBar-submit.zip \
  --keychain-profile "$SCOPE_NOTARY_PROFILE" \
  --wait
xcrun stapler staple macos/dist/ScopeBar.app
xcrun stapler validate macos/dist/ScopeBar.app
ditto -c -k --keepParent macos/dist/ScopeBar.app macos/dist/ScopeBar-1.0.0rc4.zip
```

Credentials stay in the signing Mac’s login keychain — never print or commit them.

## Homebrew local smoke (no public tap)

```bash
# Throwaway tap + isolated appdir; restores beqaks/tap afterward
bash packaging/homebrew/test-local.sh
```

`brew style` must be clean. `brew audit --strict --new` against placeholder GitHub URLs will report **expected** failures while the repo is private / the tag+Release do not exist yet:

- homepage / source / binary URL HTTP 404
- “GitHub repository not notable enough”
- (local `file://` smoke only) “Use `sha256 :no_check` when URL is unversioned”

Those clear after the repo is public and `v*` + Release assets exist. Do not “fix” them by weakening the formula/cask.

Canonical formula/cask sources: `packaging/homebrew/`. See `docs/design/DISTRIBUTION.md` and `docs/INSTALL.md`.

## Version bump

1. Edit `pyproject.toml` `version`.
2. Add a `CHANGELOG.md` section.
3. Re-run `bash scripts/release.sh --prepare`.
4. Open PR; merge when CI is green.
5. Beqa cuts the tag when ready to publish.
