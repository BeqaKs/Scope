# Releasing Scope Guard

**Single version source of truth:** `pyproject.toml` → `project.version` (currently `1.0.0rc4`).  
CLI (`scope --version` / `scope version`), ScopeBar `CFBundleShortVersionString`, Homebrew cask `version`, and git tag `v*` must all match.

**Agents never publish.** No git tags, GitHub Releases, tap pushes, PyPI uploads, or Apple notary submits unless Beqa runs them explicitly.

## CI policy (Actions minutes)

GitHub-hosted Actions minutes for this private repo are exhausted until 2027-01-01.
Linux Test CI runs on Beqa’s **homelab self-hosted runner** (labels `self-hosted`,
`linux`, `scope-ci`) — see D074. macOS jobs run on Beqa’s **Mac self-hosted runner**
(labels `self-hosted`, `macOS`, `scope-ci-mac`) — see D075. Keep coverage lean
(D073 + D074 + D075). **Fork PRs never run** on either self-hosted runner.

| Event | What runs |
| --- | --- |
| `pull_request` → `main` (same repo only) | Always (serial, self-hosted Linux): `path filter` → `ruff` → `pytest`. Docs-only PRs (`docs/**`, `**/*.md`, `LICENSE`, `artifacts/**`) skip the workflow. Packaging + macOS (`ScopeBar` swift build/test + pytest) only when heavy paths change (`src/**`, `macos/**`, `packaging/**`, `pyproject.toml`, `scripts/**`, `.github/workflows/**`). |
| `push` → `main` | Same docs `paths-ignore`. Non-docs pushes run Linux Test jobs on the lab runner and macOS jobs on `mac`. Feature branches do **not** get `push` CI — only the PR event. |
| `workflow_dispatch` | Linux on the lab + macOS on `mac` (input `run_macos` retained; default on). Never hosted macOS. |
| `push` tags `v*` | `release.yml` only (untouched, tag-gated): build + TestPyPI (`rc` in tag) or PyPI (final). No new publish paths. |

Every job has `timeout-minutes` and workflow `concurrency` cancels superseded runs on the same ref. Linux jobs use a fresh workspace venv (system `python3`) and drop it afterward. Mac jobs isolate `HOME` / `SCOPE_HOME` / `XDG_*` under `${{ runner.temp }}`.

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

## Publish checklist (Beqa)

1. CI green on `main` (ruff, linux pytest, packaging on the lab runner; ScopeBar + macOS pytest on the Mac runner when heavy paths change).
2. Cut tag `brew-v1.0.0rc4` (or next version) on `BeqaKs/Scope` for private Homebrew; use `v*` only when intending TestPyPI/PyPI.
3. Attach `macos/dist/ScopeBar-<version>.zip` to the GitHub Release.
4. Formula tarball sha256 (exists only after the tag):
   ```bash
   bash scripts/homebrew_update_formula.sh brew-v1.0.0rc4 packaging/homebrew/Formula/scope-guard.rb
   ```
5. Notarize when Gatekeeper-clean downloads are required:
   ```bash
   bash macos/release.sh --notarize
   ```
   Then re-attach the stapled zip and refresh the cask `sha256`.
6. Copy `packaging/homebrew/Formula/` + `Casks/` into `BeqaKs/homebrew-tap` and push **that** repo (keep private until launch).
7. Tag push runs `.github/workflows/release.yml` → TestPyPI for `rc` tags, PyPI for final tags (Trusted Publishing).
8. Smoke: `brew install --cask beqaks/tap/scope-bar && scope init && scope doctor`.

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
