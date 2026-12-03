# Homebrew packaging (local → future `BeqaKs/homebrew-tap`)

**Do not publish from agents.** Beqa copies these files into `BeqaKs/homebrew-tap` when ready.

## Layout

| Path | Role |
| --- | --- |
| `Formula/scope-guard.rb` | Python virtualenv formula (`scope` CLI + `[watch]` resources); **runtime-only** `python@3.13` (no rust/llvm/libyaml — D052) |
| `Casks/scope-bar.rb` | Notarized `ScopeBar.app` zip (`depends_on formula: "scope-guard"`) |
| `dist/` | Local-only artifacts (gitignored): lean sdist, zip copy, test appdir |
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
# From repo root, with notarized zip already at macos/dist/ScopeBar-1.0.0rc1.zip
bash packaging/homebrew/test-local.sh
```

The script:

1. Builds a lean `scope-guard-*.tar.gz` via `git archive`
2. Creates / trusts tap `beqaks/scope-local`
3. Patches formula/cask URLs to `file://` under `packaging/homebrew/dist/`
4. Installs with `HOMEBREW_CASK_OPTS=--appdir=…/dist/Applications` (never `/Applications` or `~/Applications`)
5. Checks `scope --version`, `spctl`, optional `brew audit`
6. `brew uninstall` + `brew untap` cleanup

## Publishing checklist (Beqa)

1. Tag `v1.0.0rc1` (or final `v1.0.0`) and GitHub Release
2. Attach `ScopeBar-<version>.zip` from `macos/release.sh`; set cask `sha256`
3. Set formula `url`/`sha256` to the GitHub archive tarball (or PyPI sdist)
4. Copy `Formula/` + `Casks/` into **`BeqaKs/homebrew-tap`** and push that repo
5. Users: `brew tap beqaks/tap` then `brew install --cask beqaks/tap/scope-bar`
