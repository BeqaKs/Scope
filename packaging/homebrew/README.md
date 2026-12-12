# Homebrew packaging (local → future `BeqaKs/homebrew-tap`)

**Do not publish from agents.** Beqa copies these files into `BeqaKs/homebrew-tap` when ready.

## Public vs private asset URLs

| Stage | Formula / cask `url` | Token |
| --- | --- | --- |
| **Private beta (current tree)** | GitHub Releases **API** asset URLs (`api.github.com/.../releases/assets/…`) | `HOMEBREW_GITHUB_API_TOKEN` (repo scope) or `gh auth token` via `scope update` |
| **Public launch** | Public tag tarball / Release browser download URLs (no API asset id) | **None** |

Do not leave the private API + token path as the documented default after the
repo and tap go public. Refresh with
`bash scripts/homebrew_update_formula.sh <tag> packaging/homebrew/Formula/scope-guard.rb`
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
