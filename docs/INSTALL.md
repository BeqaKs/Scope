# Installing Scope Guard (Mac first)

**Product / Homebrew formula:** Scope Guard (`scope-guard`).  
**PyPI distribution:** [`getscope`](https://pypi.org/project/getscope/) (`scope` and `scope-guard` were unavailable).  
**CLI command:** always **`scope`**.

[`scope` on PyPI](https://pypi.org/project/scope/) is an unrelated metrics package. Scope Guard is **not** on Homebrew core.

Friendly overview: [`../README.md`](../README.md) · FAQ: [`FAQ.md`](./FAQ.md).

## Versioning

| Stage | Version (PEP 440) | Git tag example | Publishes to |
| --- | --- | --- | --- |
| Pre-release / test | `1.0.0rcN` | `brew-v1.0.0rcN` or `v1.0.0rcN` (TestPyPI) | Tap prerelease / TestPyPI |
| Stable | `1.0.0` | `brew-v1.0.0` (Homebrew) + `v1.0.0` (PyPI) | Public tap + PyPI |

Full release runbook: [`RELEASING.md`](./RELEASING.md) (`bash scripts/release.sh --dry-run`).

## Works today

```bash
brew install beqaks/tap/scope-guard
brew install --cask beqaks/tap/scope-bar
scope init
```

No GitHub token. The cask depends on formula `scope-guard`, so
`brew install --cask beqaks/tap/scope-bar` alone also pulls the CLI. Packaging
sources: [`packaging/homebrew/`](../packaging/homebrew/).

Curl one-liner (cask → formula → pipx → uv):

```bash
curl -fsSL https://raw.githubusercontent.com/BeqaKs/Scope/main/scripts/install.sh | bash
scope init
```

The script lives at [`scripts/install.sh`](../scripts/install.sh).

Without the tap:

```bash
# pipx
pipx install "git+https://github.com/BeqaKs/Scope.git"

# or uv
uv tool install "git+https://github.com/BeqaKs/Scope.git"

scope init
```

Dev checkout:

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
scope init -y
```

## First run

`scope init` runs an install wizard (OpenClaw-inspired, simpler): welcome + environment checks, agent multiselect, policy preset, Codex trust consent, optional ScopeBar at login, a review screen before any writes, then apply with spinners and a summary that includes undo steps. Use `scope init -y` / `--non-interactive` for scripts; without a TTY the wizard requires those flags. `-y` alone does **not** record Codex trust — pass `--trust-codex-hooks` for explicit non-interactive consent.

`scope uninstall --adapter all` restores those backups.

## Updating

```bash
scope update                 # confirm, then upgrade + refresh managed hooks
scope update -y              # non-interactive
scope update --check         # show installed vs available; change nothing
```

| How you installed | What `scope update` does |
| --- | --- |
| **Homebrew** `beqaks/tap/scope-guard` | `brew update` + `brew upgrade scope-guard`; upgrades cask `scope-bar` only if installed; quits/relaunches ScopeBar when the cask moves; then repairs managed hooks and prints a short doctor summary |
| **pipx** | Prints `pipx upgrade getscope` (or git reinstall); refreshes hooks |
| **pip / venv** | Prints the one-line `pip install -U …` command; refreshes hooks |
| **Editable checkout** | Prints `git pull` + `pip install -e ".[dev]"`; refreshes hooks |

Stable formula/cask URLs are public GitHub Release browser downloads — no
`HOMEBREW_GITHUB_API_TOKEN`. `scope update` upgrades via brew when you
installed from the tap.

`scope update` never rewrites user rules files (`~/.scope/rules.toml` when present).

## Homebrew tap

| Path in Scope repo | Purpose |
| --- | --- |
| `packaging/homebrew/Formula/scope-guard.rb` | Virtualenv formula + `[watch]` resources — copy into the tap |
| `packaging/homebrew/Casks/scope-bar.rb` | Notarized ScopeBar cask (`depends_on` the formula) |
| `Formula/scope-guard.rb` | Legacy stub pointer (prefer `packaging/homebrew/`) |
| `scripts/homebrew_update_formula.sh` | Fill `url` / `sha256` from an **existing** tag tarball |
| `scripts/homebrew_set_public_assets.sh` | Point formula/cask at public Release download URLs |
| `packaging/homebrew/test-local.sh` | Throwaway local tap smoke (no publish) |

- Tap repo: **`BeqaKs/homebrew-tap`** (`beqaks/tap`)
- Install line: **`brew install --cask beqaks/tap/scope-bar`**

## PyPI Trusted Publishing (OIDC)

Workflow: [`.github/workflows/release.yml`](../.github/workflows/release.yml)

- Tag push `v*` → build sdist + wheel
- Tag name contains `rc` → publish to **TestPyPI**
- Otherwise → publish to **PyPI**
- Auth: GitHub OIDC Trusted Publishing — **no API tokens in the repo**

### One-time steps Beqa does (human gate)

Do **not** automate these from agents:

#### A. Version / tags (when ready to smoke-test)

1. Confirm `pyproject.toml` `project.version` is `1.0.0rc5` (or next `rcN`) — single source of truth; CLI reads package metadata.
2. Cut tag `brew-v1.0.0rc5` (private Homebrew) or `v1.0.0rc5` (TestPyPI) on `BeqaKs/Scope`.
3. Run `bash scripts/homebrew_update_formula.sh brew-v1.0.0rc5` (or refresh private API asset URLs).
4. Copy updated `Formula/scope-guard.rb` into `BeqaKs/homebrew-tap` and push **that** tap when you want brew smokers.
5. Mac smoke: `brew install beqaks/tap/scope-guard && scope init && scope doctor`.

#### B. PyPI / TestPyPI accounts + pending trusted publishers

1. Create accounts on [pypi.org](https://pypi.org) and [test.pypi.org](https://test.pypi.org) (separate sites).
2. On **TestPyPI** → Account settings → Publishing → **Add a new pending publisher**:
   - PyPI project name: `getscope`
   - Owner: `BeqaKs`
   - Repository: `Scope`
   - Workflow name: `release.yml`
   - Environment name: `testpypi`
3. On **PyPI** → same pending publisher, Environment name: `pypi`.
4. In GitHub repo **Settings → Environments**, create environments **`testpypi`** and **`pypi`**. For **`pypi`**, require manual approval on each run.
5. First successful tag workflow creates the project automatically via the pending publisher.
6. Stable release: brew cut `force_version=1.0.0`, then tag `v1.0.0` (no `rc`) → PyPI.

Until trusted publishers land, use **Homebrew** or **pipx/uv from git** /
`scripts/install.sh`.
