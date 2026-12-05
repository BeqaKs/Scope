# Cask: scope-bar — Developer ID–signed ScopeBar.app (notarize before public download)
#
# License: Apache-2.0 (declared on formula scope-guard; Homebrew cask DSL has
# no license stanza). Copyright 2026 Beqa Ksovreli.
#
# Single-command UX (recommended):
#   brew install --cask beqaks/tap/scope-bar
# pulls formula `scope-guard` via depends_on, then installs the app.
#
# url is the GitHub Release placeholder (asset created when Beqa cuts the tag).
# Refresh sha256 after building the zip:
#   bash scripts/release.sh --prepare
# Local tests patch url to file://…/ScopeBar-<version>.zip.
# Agents do not create tags/releases or push the tap.

cask "scope-bar" do
  version "1.0.0rc2"
  sha256 "db069e8f88eb913d5173ba08fb01809566337db23e4a8defec5454e80a4064e8"

  # Private release zip via GitHub API asset URL (browser download URLs 404).
  # Asset id will be refreshed for ScopeBar-1.0.0rc2.zip on tag brew-v1.0.0rc2 after release.
  # Requires HOMEBREW_GITHUB_API_TOKEN with repo scope.
  url "https://api.github.com/repos/BeqaKs/Scope/releases/assets/832310742",
      header: [
        "Accept: application/octet-stream",
        "Authorization: Bearer #{ENV.fetch("HOMEBREW_GITHUB_API_TOKEN")}",
      ]
  name "Scope Guard"
  desc "Menu bar companion for Scope Guard (knight + activity)"
  homepage "https://github.com/BeqaKs/Scope"

  # Same-tap formula. Use the short token when the tap providing this cask is installed.
  depends_on formula: "scope-guard"
  depends_on macos: :ventura

  app "ScopeBar.app"

  # Do not zap ~/.scope — that is CLI/user state, not cask clutter.
  zap trash: "~/Library/Preferences/com.beqaks.scope.guard.bar.plist"
end
