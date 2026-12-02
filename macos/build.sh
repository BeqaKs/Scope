#!/usr/bin/env bash
# Build ScopeBar.app on Beqa's Mac (Swift 5.9+ / Xcode CLT). Homelab does not run this.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
PKG="$ROOT/ScopeBar"
DIST="${SCOPE_BAR_DIST:-$ROOT/dist}"
APP="$DIST/ScopeBar.app"
BIN_NAME="ScopeBar"
CONFIG="${1:-release}"

if ! command -v swift >/dev/null 2>&1; then
  echo "error: swift not found — install Xcode or Xcode Command Line Tools" >&2
  exit 1
fi

echo "Building ScopeBar ($CONFIG)…"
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

cat >"$APP/Contents/Info.plist" <<'PLIST'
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
  <string>1.0.0</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>LSUIElement</key>
  <true/>
  <key>NSUserNotificationAlertStyle</key>
  <string>banner</string>
</dict>
</plist>
PLIST

# Ad-hoc sign for local Mac runs (Developer ID / notarize later).
codesign --force --deep --sign - "$APP"
echo "Built $APP"
echo "Run:  open \"$APP\"   or   bash \"$ROOT/run.sh\""
