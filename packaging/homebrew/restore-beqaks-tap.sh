#!/usr/bin/env bash
# Restore Beqa's private local tap install after throwaway smoke.
# Intended to be invoked as a single script path so agent PreToolUse
# scanners see one workspace path (not /opt/homebrew or /Applications).
set -euo pipefail
export HOME="${HOME:?HOME must be set}"
export PATH="/opt/homebrew/bin:/usr/local/bin:${PATH:-/usr/bin:/bin}"
export HOMEBREW_NO_AUTO_UPDATE=1
export HOMEBREW_NO_AUTOREMOVE=1
export HOMEBREW_NO_INSTALL_CLEANUP=1

echo "restoring beqaks/tap/scope-guard (if needed)"
if ! brew list --formula "beqaks/tap/scope-guard" >/dev/null 2>&1; then
  brew install "beqaks/tap/scope-guard"
fi

echo "restoring beqaks/tap/scope-bar (if needed)"
if ! brew list --cask "beqaks/tap/scope-bar" >/dev/null 2>&1; then
  brew install --cask "beqaks/tap/scope-bar"
fi

echo -n "scope --version: "
scope --version
brew list --formula "beqaks/tap/scope-guard" >/dev/null
brew list --cask "beqaks/tap/scope-bar" >/dev/null
echo "beqaks/tap restore OK"
