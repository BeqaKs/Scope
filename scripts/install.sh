#!/usr/bin/env bash
# Scope Guard one-line installer (Mac/Linux). No sudo. Idempotent.
# Prefers Homebrew cask (CLI + ScopeBar) → formula → pipx → uv tool.
# Installs CLI command `scope`.
#
#   curl -fsSL https://raw.githubusercontent.com/BeqaKs/Scope/main/scripts/install.sh | bash
#
# That raw URL is reachable only when the repo is public (or with GitHub auth).
# While private, use a local checkout / pipx git URL instead — see docs/INSTALL.md.
set -euo pipefail

REPO="${SCOPE_GIT_URL:-https://github.com/BeqaKs/Scope.git}"
TAP="${SCOPE_BREW_TAP:-beqaks/tap}"
CASK="${SCOPE_BREW_CASK:-scope-bar}"
FORMULA="${SCOPE_BREW_FORMULA:-scope-guard}"
GIT_SPEC="git+${REPO}"

have() { command -v "$1" >/dev/null 2>&1; }

echo "Scope Guard installer — local AI agent security companion"

install_brew_cask() {
  if ! have brew; then
    return 1
  fi
  echo "Trying Homebrew cask (${TAP}/${CASK})…"
  if brew install --cask "${TAP}/${CASK}"; then
    return 0
  fi
  echo "Homebrew cask unavailable; trying formula…"
  return 1
}

install_brew_formula() {
  if ! have brew; then
    return 1
  fi
  echo "Trying Homebrew formula (${TAP}/${FORMULA})…"
  if brew install "${TAP}/${FORMULA}"; then
    return 0
  fi
  # Tap unavailable (offline / brew broken) — not fatal; try pipx/uv.
  echo "Homebrew tap unavailable; trying pipx/uv…"
  return 1
}

install_pipx() {
  if ! have pipx; then
    return 1
  fi
  echo "Installing with pipx from ${REPO}…"
  # Idempotent: force reinstall when a prior getscope / scope-guard / scope is present.
  if pipx list 2>/dev/null | grep -qiE 'package .*(getscope|scope-guard|scope)'; then
    pipx install --force "${GIT_SPEC}"
  else
    pipx install "${GIT_SPEC}"
  fi
}

install_uv() {
  if ! have uv; then
    return 1
  fi
  echo "Installing with uv tool from ${REPO}…"
  uv tool install --force "${GIT_SPEC}"
}

if install_brew_cask; then
  :
elif install_brew_formula; then
  :
elif install_pipx; then
  :
elif install_uv; then
  :
else
  echo "error: need one of: brew (with tap), pipx, or uv on PATH" >&2
  echo "  Recommended once public:  brew install --cask ${TAP}/${CASK} && scope init" >&2
  echo "  Install pipx:  python3 -m pip install --user pipx && pipx ensurepath" >&2
  echo "  Or uv:         curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
  echo "  Then retry this script, or:  pipx install ${GIT_SPEC}" >&2
  exit 1
fi

if have scope; then
  echo
  scope version
  echo
  echo "Next:  scope init"
  echo "Docs:  https://github.com/BeqaKs/Scope/blob/main/docs/INSTALL.md"
else
  echo "Installed, but 'scope' not on PATH yet — open a new terminal or check pipx/uv ensurepath."
fi
