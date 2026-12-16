# Homebrew packaging (`BeqaKs/homebrew-tap`)

Canonical formula/cask for tap **`beqaks/tap`**. The release workflow copies
these into public `BeqaKs/homebrew-tap` on **stable** brew cuts only.
Prereleases publish GitHub Release assets but do not move the public tap.

## Public vs private asset URLs

| Stage | Formula / cask `url` | Tap bump | Token |
| --- | --- | --- | --- |
| **rc / prerelease** | GitHub Release assets only (no tap rewrite) | **No** | **None** |
| **Stable `X.Y.Z`** | Public browser download URLs (`…/releases/download/brew-v…/…`) | **Yes** | **None** |

Stable cuts use `scripts/homebrew_set_public_assets.sh` (also accepts `X.Y.ZrcN`
for local/tests). Legacy `scripts/homebrew_set_private_assets.sh` still rewrites
API **or** public download URLs to API asset IDs when needed. For a manual
refresh: `bash scripts/homebrew_update_formula.sh <tag> packaging/homebrew/Formula/scope-guard.rb`
and point the cask at the public `ScopeBar-<version>.zip` Release asset.

## Layout

| Path | Role |
| --- | --- |
| `Formula/scope-guard.rb` | Python virtualenv formula (`scope` CLI + `[watch]` resources); **runtime-only** `python@3.13` (no rust/llvm/libyaml — D052); Typer pin `<0.29` (D064) |
| `Casks/scope-bar.rb` | `ScopeBar.app` zip (`depends_on formula: "scope-guard"`); placeholder GitHub Release URL |
| `dist/` | Local-only artifacts (gitignored): lean sdist, zip copy, test appdir, audit logs |
| `test-local.sh` | Throwaway tap `beqaks/scope-local` smoke (isolated `--appdir`) |

## Single-command UX

Homebrew **cannot** make a formula `depends_on cask:`. The reliable one-shot install is:

```bash
brew install --cask beqaks/tap/scope-bar
```

That cask `depends_on formula: "scope-guard"`, so Brew installs the CLI first, then the app.

CLI-only:

```bash
brew install beqaks/tap/scope-guard
```

(`caveats` print the cask line.)

## Local smoke (throwaway tap)

```bash
# From repo root, after: bash macos/release.sh --sign-only
bash packaging/homebrew/test-local.sh
```

The script:

1. Builds a lean `scope-guard-*.tar.gz` via `git archive`
2. Creates / trusts tap `beqaks/scope-local`
3. Patches formula/cask URLs to `file://` under `packaging/homebrew/dist/`
4. Installs with `HOMEBREW_CASK_OPTS=--appdir=…/dist/Applications` (never `/Applications` or `~/Applications`)
5. Checks `scope --version`, `spctl`, `brew style` / `brew audit --strict --new`
6. `brew uninstall` + `brew untap` cleanup — leaves `beqaks/tap` install alone

## sha256 update step

| Artifact | When sha256 is known | Command |
| --- | --- | --- |
| ScopeBar zip (cask) | After `macos/release.sh --sign-only` (or `--notarize`) | `bash scripts/release.sh --prepare` |
| Formula GitHub tag tarball | **After** Beqa cuts `v*` tag | `bash scripts/homebrew_update_formula.sh brew-v1.0.0rc4 packaging/homebrew/Formula/scope-guard.rb` |

Formula keeps a zero placeholder sha256 until the tag exists. Cask points at the GitHub Release asset URL; refresh sha256 whenever the zip is rebuilt.

## Publishing checklist (Beqa)

See [`docs/RELEASING.md`](../../docs/RELEASING.md). Short form:

1. `bash scripts/release.sh --prepare` (local)
2. Tag `brew-v1.0.0rc4` (private Homebrew) or `v1.0.0` (final) and GitHub Release
3. Attach `ScopeBar-<version>.zip`; refresh formula tarball sha256 after the tag
4. Optional: `bash macos/release.sh --notarize` then refresh cask sha256
5. Copy `Formula/` + `Casks/` into **`BeqaKs/homebrew-tap`** and push that repo
6. Users: `brew tap beqaks/tap` then `brew install --cask beqaks/tap/scope-bar`
