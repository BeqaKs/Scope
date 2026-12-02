# Installing Scope (Mac first)

CLI command is always **`scope`**. The PyPI / dist name is **`scope-guard`** because [`scope` on PyPI](https://pypi.org/project/scope/) is an unrelated metrics package.

## Happy path (after Beqa publishes the tap)

```bash
brew install beqaks/scope/scope
scope init
```

## Works today (no new repos / tags required)

```bash
# pipx (recommended without brew tap)
pipx install "git+https://github.com/BeqaKs/Scope.git"

# or uv
uv tool install "git+https://github.com/BeqaKs/Scope.git"

# or one-liner (prefers brew tap, then pipx, then uv — no sudo)
curl -fsSL https://raw.githubusercontent.com/BeqaKs/Scope/main/scripts/install.sh | bash

scope init
```

Dev checkout:

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
scope init -y
```

## First run

`scope init` detects Cursor / Claude Code / Codex, asks which to protect (or `scope init -y` for non-interactive), backs up configs, installs hooks, prints Codex `/hooks` trust steps when needed, and runs `scope doctor`.

`scope uninstall --adapter all` restores those backups.

## Homebrew tap layout (prepared in this repo)

| Path in Scope repo | Purpose |
| --- | --- |
| `Formula/scope.rb` | Formula template (copy into the tap) |
| `scripts/homebrew_update_formula.sh` | Fill `url` / `sha256` from a **existing** tag tarball |

Recommended tap repo name: **`BeqaKs/homebrew-scope`**  
Install line: **`brew install beqaks/scope/scope`**

## One-time steps Beqa must approve / do

Do **not** automate these from agents — human gate:

1. **Confirm dist name** `scope-guard` on PyPI (CLI stays `scope`). Create PyPI project when ready to publish (optional for brew-from-git).
2. **Create empty GitHub repo** `BeqaKs/homebrew-scope` (Homebrew tap). Copy `Formula/scope.rb` into `Formula/scope.rb` on that repo.
3. **Cut a git tag + GitHub Release** on `BeqaKs/Scope` (e.g. `v0.4.0`) when ready.
4. **Run** `bash scripts/homebrew_update_formula.sh v0.4.0` and push the updated formula to `homebrew-scope`.
5. **Smoke on Mac:** `brew install beqaks/scope/scope && scope init && scope doctor`.
6. **Optional:** `pip publish` of `scope-guard` so `pipx install scope-guard` works without git.

Until steps 2–4 land, use **pipx/uv from git** or `scripts/install.sh` (falls back automatically).
