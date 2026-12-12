# Installing Scope Guard (Mac first)

**Product / dist name:** Scope Guard (`scope-guard` on PyPI and Homebrew).  
**CLI command:** always **`scope`**.

[`scope` on PyPI](https://pypi.org/project/scope/) is an unrelated metrics package — we use **`scope-guard`**.

## Versioning

| Stage | Version (PEP 440) | Git tag example | Publishes to |
| --- | --- | --- | --- |
| Pre-release / test | `1.0.0rcN` | `brew-v1.0.0rcN` (private Homebrew) or `v1.0.0rcN` (TestPyPI) | Private tap / TestPyPI |
| First public release | `1.0.0` | `v1.0.0` | PyPI + public Homebrew tap |

Current tree version: **`1.0.0rc4`**. Agents must **not** create tags or GitHub Releases — Beqa cuts them when ready.

Full release runbook: [`RELEASING.md`](./RELEASING.md) (`bash scripts/release.sh --dry-run`).

## Happy path (public launch)

```bash
brew install --cask beqaks/tap/scope-bar
scope init
```

That cask pulls formula `scope-guard` (CLI), then installs ScopeBar.app.
CLI-only: `brew install beqaks/tap/scope-guard` then `scope init`.
Packaging sources: [`packaging/homebrew/`](../packaging/homebrew/).

Curl one-liner (same preference order: cask → formula → pipx → uv):

```bash
curl -fsSL https://raw.githubusercontent.com/BeqaKs/Scope/main/scripts/install.sh | bash
scope init
```

The script lives at [`scripts/install.sh`](../scripts/install.sh). The raw URL
works once the **repo is public**. While private it 404s without GitHub auth —
that is expected, not a missing file.

## Works today (private repo / private tap)

Installing from a **git URL** needs collaborator access, or a local checkout.
Private Homebrew release assets also need a token (friends beta only — not the
public launch path):

```bash
export HOMEBREW_GITHUB_API_TOKEN="$(gh auth token)"   # private assets only
brew install --cask beqaks/tap/scope-bar && scope init
```

Without the tap:

```bash
# pipx (recommended without brew tap)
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
| **pipx** | Prints `pipx upgrade scope-guard` (or git reinstall); refreshes hooks |
| **pip / venv** | Prints the one-line `pip install -U …` command; refreshes hooks |
| **Editable checkout** | Prints `git pull` + `pip install -e ".[dev]"`; refreshes hooks |

**Private beta only:** formula/cask currently point at private GitHub Release
API asset URLs, so brew needs `HOMEBREW_GITHUB_API_TOKEN` (repo scope). If unset,
`scope update` fills it for the brew subprocess from `gh auth token` when `gh`
is logged in — the token is never printed. **At public launch**, Beqa switches
the tap formula/cask to public tag / Release browser URLs (no token). Until then
do not document the token path as the default install.

`scope update` never rewrites user rules files (`~/.scope/rules.toml` when present).

## Homebrew tap

| Path in Scope repo | Purpose |
| --- | --- |
| `packaging/homebrew/Formula/scope-guard.rb` | Virtualenv formula + `[watch]` resources — copy into the tap |
| `packaging/homebrew/Casks/scope-bar.rb` | Notarized ScopeBar cask (`depends_on` the formula) |
| `Formula/scope-guard.rb` | Legacy stub pointer (prefer `packaging/homebrew/`) |
| `scripts/homebrew_update_formula.sh` | Fill `url` / `sha256` from an **existing** tag tarball |
| `packaging/homebrew/test-local.sh` | Throwaway local tap smoke (no publish) |

- Tap repo: **`BeqaKs/homebrew-tap`** (private for now; public at launch)
- Install line: **`brew install --cask beqaks/tap/scope-bar`**
- Agents prepare packaging here; **do not push to the tap** until Beqa does.

## PyPI Trusted Publishing (OIDC)

Workflow: [`.github/workflows/release.yml`](../.github/workflows/release.yml)

- Tag push `v*` → build sdist + wheel
- Tag name contains `rc` → publish to **TestPyPI**
- Otherwise → publish to **PyPI**
- Auth: GitHub OIDC Trusted Publishing — **no API tokens in the repo**

### One-time steps Beqa does (human gate)

Do **not** automate these from agents:

#### A. Version / tags (when ready to smoke-test)

1. Confirm `pyproject.toml` `project.version` is `1.0.0rc4` (or next `rcN`) — single source of truth; CLI reads package metadata.
2. Cut tag `brew-v1.0.0rc4` (private Homebrew) or `v1.0.0rc4` (TestPyPI) on `BeqaKs/Scope`.
3. Run `bash scripts/homebrew_update_formula.sh brew-v1.0.0rc4` (or refresh private API asset URLs).
4. Copy updated `Formula/scope-guard.rb` into `BeqaKs/homebrew-tap` and push **that** tap when you want brew smokers.
5. Mac smoke: `brew install beqaks/tap/scope-guard && scope init && scope doctor`.

#### B. PyPI / TestPyPI accounts + pending trusted publishers

1. Create accounts on [pypi.org](https://pypi.org) and [test.pypi.org](https://test.pypi.org) (separate sites).
2. On **TestPyPI** → Account settings → Publishing → **Add a new pending publisher**:
   - PyPI project name: `scope-guard`
   - Owner: `BeqaKs`
   - Repository: `Scope`
   - Workflow name: `release.yml`
   - Environment name: `testpypi`
3. On **PyPI** → same pending publisher, Environment name: `pypi`.
4. In GitHub repo **Settings → Environments**, create environments **`testpypi`** and **`pypi`**. For **`pypi`**, require manual approval on each run.
5. First successful tag workflow creates the project automatically via the pending publisher.
6. First public release: bump to `1.0.0`, tag `v1.0.0` (no `rc`) → PyPI. Make `homebrew-tap` public at launch.

Until A/B land, use **pipx/uv from git** or `scripts/install.sh` (falls back automatically).
