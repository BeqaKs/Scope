# Cask: scope-bar — notarized ScopeBar.app
#
# License: Apache-2.0 (declared on formula scope-guard; Homebrew cask DSL has
# no license stanza). Copyright 2026 Beqa Ksovreli.
#
# Single-command UX (recommended):
#   brew install --cask beqaks/tap/scope-bar
# pulls formula `scope-guard` via depends_on, then installs the app.
#
# url/sha256 below use the GitHub Release placeholder. Local tests patch url to
# file://…/ScopeBar-1.0.0rc1.zip (sha256 already matches the notarized artifact).
# Agents do not create tags/releases or push the tap.

cask "scope-bar" do
  version "1.0.0rc1"
  sha256 "4502ade65bf220cfd6a4e5345ce5556197e3fd636b881da5ee7a8bb86304c4c6"

  # Placeholder — Beqa attaches ScopeBar-<version>.zip to the GitHub Release for tag v<version>.
  url "https://github.com/BeqaKs/Scope/releases/download/v#{version}/ScopeBar-#{version}.zip"
  name "Scope Guard"
  desc "Menu bar companion for Scope Guard (knight + activity)"
  homepage "https://github.com/BeqaKs/Scope"

  # Same-tap formula. Use the short token when the tap providing this cask is installed.
  depends_on formula: "scope-guard"
  depends_on macos: :ventura

  app "ScopeBar.app"

  # Do not zap ~/.scope — that is CLI/user state, not cask clutter.
  zap trash: [
    "~/Library/Preferences/com.beqaks.scope.guard.bar.plist",
  ]
end
