# Cask: scope-bar — Developer ID–signed ScopeBar.app (notarize before public download)
#
# License: Apache-2.0 (declared on formula scope-guard; Homebrew cask DSL has
# no license stanza). Copyright 2026 Beqa.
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
  version "1.0.0rc7"
  sha256 "23bf68dcd0ad18676cce12911d0b4613a98fee0f6b2c4085cc98f206f6b34cc3"

  # Private release zip via GitHub API asset URL (browser download URLs 404).
  # Asset id is for ScopeBar-1.0.0rc7.zip on tag brew-v1.0.0rc7.
  # Token optional at load time so uninstall/info/list work; download needs
  # HOMEBREW_GITHUB_API_TOKEN (repo scope).
  github_api_token = ENV.fetch("HOMEBREW_GITHUB_API_TOKEN", nil)
  download_headers = ["Accept: application/octet-stream"]
  download_headers << "Authorization: Bearer #{github_api_token}" if github_api_token
  url "https://api.github.com/repos/BeqaKs/Scope/releases/assets/878466914",
      header: download_headers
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
