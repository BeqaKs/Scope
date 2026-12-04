#!/usr/bin/env bash
# Build ScopeBar.app on Beqa's Mac (Swift 5.9+ / Xcode CLT). Homelab does not run this.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$ROOT/.." && pwd)"
PKG="$ROOT/ScopeBar"
DIST="${SCOPE_BAR_DIST:-$ROOT/dist}"
APP="$DIST/ScopeBar.app"
BIN_NAME="ScopeBar"
CONFIG="${1:-release}"

if ! command -v swift >/dev/null 2>&1; then
  echo "error: swift not found — install Xcode or Xcode Command Line Tools" >&2
  exit 1
fi

# Shared semver with the Python package (DISTRIBUTION.md Q5 / D048).
PYPROJECT="$REPO_ROOT/pyproject.toml"
if [[ ! -f "$PYPROJECT" ]]; then
  echo "error: pyproject.toml missing at $PYPROJECT" >&2
  exit 1
fi
VERSION="$(
  python3 - "$PYPROJECT" <<'PY'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
if not m:
    raise SystemExit("version not found in pyproject.toml")
print(m.group(1))
PY
)"
# CFBundleVersion must be numeric-ish for some tools; keep digits from the shared version.
BUNDLE_VERSION="$(printf '%s' "$VERSION" | python3 -c 'import re,sys; print(re.sub(r"[^0-9]+", "", sys.stdin.read()) or "1")')"

echo "Building ScopeBar ($CONFIG) version ${VERSION} ..."
mkdir -p "$DIST"
rm -rf "$APP"

(
  cd "$PKG"
  swift build -c "$CONFIG" --product ScopeBar
)

BUILD_DIR="$(cd "$PKG" && swift build -c "$CONFIG" --show-bin-path)"
BINARY="$BUILD_DIR/$BIN_NAME"
if [[ ! -x "$BINARY" ]]; then
  echo "error: binary missing at $BINARY" >&2
  exit 1
fi

mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BINARY" "$APP/Contents/MacOS/$BIN_NAME"
chmod +x "$APP/Contents/MacOS/$BIN_NAME"
# Bundled Pixelify Sans (OFL) — loaded via CTFontManagerRegisterFontsForURL at launch.
mkdir -p "$APP/Contents/Resources/Fonts"
cp "$PKG/Sources/ScopeBar/Resources/Fonts/PixelifySans.ttf" "$PKG/Sources/ScopeBar/Resources/Fonts/OFL.txt" \
  "$APP/Contents/Resources/Fonts/"

# Generate Info.plist (version from pyproject; URL scheme for CLI contract).
cat >"$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleExecutable</key>
  <string>ScopeBar</string>
  <key>CFBundleIdentifier</key>
  <string>com.beqaks.scope.guard.bar</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>Scope Guard</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>${VERSION}</string>
  <key>CFBundleVersion</key>
  <string>${BUNDLE_VERSION}</string>
  <key>CFBundleURLTypes</key>
  <array>
    <dict>
      <key>CFBundleURLName</key>
      <string>com.beqaks.scope.guard.bar</string>
      <key>CFBundleURLSchemes</key>
      <array>
        <string>scopebar</string>
      </array>
    </dict>
  </array>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>LSUIElement</key>
  <true/>
  <key>NSUserNotificationAlertStyle</key>
  <string>banner</string>
</dict>
</plist>
PLIST

# Ad-hoc sign for local Mac runs. Public/release artifacts use macos/release.sh
# (Developer ID + hardened runtime + notarize) — see docs/design/DISTRIBUTION.md.
codesign --force --sign - "$APP"
echo "Built $APP ($VERSION) [ad-hoc]"
echo "Run:  open \"$APP\"   or   bash \"$ROOT/run.sh\""
echo "Release sign-only: bash \"$ROOT/release.sh --sign-only\""
echo "Notarize (Beqa):   bash \"$ROOT/release.sh --notarize\""
