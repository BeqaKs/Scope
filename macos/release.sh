#!/usr/bin/env bash
# Developer ID sign ScopeBar.app (hardened runtime). Notarization is opt-in.
# Credentials live in the login keychain — never printed or committed.
#
# Usage:
#   bash macos/release.sh              # sign + zip/dmg only (default; no Apple submit)
#   bash macos/release.sh --sign-only  # same as default
#   bash macos/release.sh --notarize   # sign + notarytool submit + staple (Beqa only)
#
# Env:
#   SCOPE_SIGN_IDENTITY      required — Developer ID Application identity string
#   SCOPE_NOTARY_PROFILE     required with --notarize — notarytool keychain profile
#   SCOPE_BAR_DIST           default: macos/dist
#   SCOPE_NOTARY_SUBMISSION  if set, skip build/sign/submit and wait/staple this id
#   SCOPE_SKIP_BUILD         if 1, reuse existing dist/ScopeBar.app (re-sign only)
#
# Does not install to ~/Applications, tag, release, or push the tap.
# Do not hardcode Apple Team IDs or keychain profile names in this script.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
DIST="${SCOPE_BAR_DIST:-$ROOT/dist}"
APP="$DIST/ScopeBar.app"
ENTITLEMENTS="$ROOT/ScopeBar.entitlements"
IDENTITY="${SCOPE_SIGN_IDENTITY:-}"
NOTARY_PROFILE="${SCOPE_NOTARY_PROFILE:-}"
EXISTING_SUB="${SCOPE_NOTARY_SUBMISSION:-}"
DO_NOTARIZE=0

die() { echo "error: $*" >&2; exit 1; }

usage() {
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
}

for arg in "$@"; do
  case "$arg" in
    --notarize) DO_NOTARIZE=1 ;;
    --sign-only) DO_NOTARIZE=0 ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $arg (use --sign-only or --notarize)" ;;
  esac
done

[[ -f "$ENTITLEMENTS" ]] || die "missing entitlements at $ENTITLEMENTS"
[[ -n "$IDENTITY" ]] || die "set SCOPE_SIGN_IDENTITY to your Developer ID Application identity"
if (( DO_NOTARIZE == 1 )) || [[ -n "$EXISTING_SUB" ]]; then
  [[ -n "$NOTARY_PROFILE" ]] || die "set SCOPE_NOTARY_PROFILE to your notarytool keychain profile name"
fi

notary_status() {
  # Prints Accepted|Invalid|Rejected|In Progress|…  (empty on transport blips)
  local out
  if ! out="$(xcrun notarytool info "$1" --keychain-profile "$NOTARY_PROFILE" 2>&1)"; then
    echo "  note: notarytool info failed (will retry): $(printf '%s' "$out" | tr '\n' ' ' | head -c 160)" >&2
    return 1
  fi
  printf '%s\n' "$out" | sed -n 's/^[[:space:]]*status:[[:space:]]*//p' | head -1
}

wait_for_notary() {
  local sub_id="$1"
  local st=""
  local i=0
  echo "Waiting for notarization id=${sub_id}..."
  while true; do
    if st="$(notary_status "$sub_id")"; then
      echo "  $(date +%H:%M:%S) status=${st}"
      case "$st" in
        Accepted) return 0 ;;
        Invalid|Rejected)
          echo "error: notarization ${st}" >&2
          xcrun notarytool log "$sub_id" --keychain-profile "$NOTARY_PROFILE" >&2 || true
          return 1
          ;;
      esac
    else
      echo "  $(date +%H:%M:%S) status=(transient error, retrying)"
    fi
    i=$((i + 1))
    # Soft warning after ~30 min; keep waiting (first-team submits can be slow).
    if (( i == 60 )); then
      echo "note: still waiting after ~30m — Apple can be slow on first Developer ID submits" >&2
    fi
    sleep 30
  done
}

package_artifacts() {
  local version="$1"
  local zip_out dmg_out sha_zip sha_dmg
  zip_out="$DIST/ScopeBar-${version}.zip"
  dmg_out="$DIST/ScopeBar-${version}.dmg"

  echo "Writing zip: $zip_out"
  rm -f "$zip_out"
  ditto -c -k --keepParent "$APP" "$zip_out"
  rm -f "$DIST/ScopeBar-submit.zip"

  echo "Writing dmg: $dmg_out"
  rm -f "$dmg_out"
  # UDZO compressed read-only image; volume name matches the product.
  hdiutil create \
    -volname "Scope Guard" \
    -srcfolder "$APP" \
    -ov -format UDZO \
    "$dmg_out" >/dev/null

  sha_zip="$(shasum -a 256 "$zip_out" | awk '{print $1}')"
  sha_dmg="$(shasum -a 256 "$dmg_out" | awk '{print $1}')"
  echo "=== artifact ==="
  echo "zip: $zip_out"
  echo "zip sha256: $sha_zip"
  echo "dmg: $dmg_out"
  echo "dmg sha256: $sha_dmg"
}

verify_signed() {
  echo "=== codesign --verify --deep --strict ==="
  codesign --verify --deep --strict --verbose=2 "$APP"

  echo "=== spctl -a -vvv -t exec ==="
  # Without a stapled notarization ticket this often fails with
  # "Unnotarized Developer ID" — that is expected for --sign-only.
  if spctl -a -vvv -t exec "$APP"; then
    echo "spctl: accepted"
  else
    echo "spctl: not accepted yet (expected until notarized + stapled)" >&2
  fi
}

print_notarize_commands() {
  local version="$1"
  local zip_submit="$DIST/ScopeBar-submit.zip"
  cat <<EOF

=== notarize later (Beqa only; not run by default) ===
# Re-zip the signed app (or reuse ScopeBar-${version}.zip):
ditto -c -k --keepParent "$APP" "$zip_submit"
xcrun notarytool submit "$zip_submit" \\
  --keychain-profile "${NOTARY_PROFILE}" \\
  --wait
xcrun stapler staple "$APP"
xcrun stapler validate "$APP"
# Then re-package stapled app:
ditto -c -k --keepParent "$APP" "$DIST/ScopeBar-${version}.zip"
# Or: bash macos/release.sh --notarize
EOF
}

staple_and_verify() {
  local version
  version="$(
    /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$APP/Contents/Info.plist" 2>/dev/null \
      || die "could not read CFBundleShortVersionString"
  )"

  echo "Stapling…"
  xcrun stapler staple "$APP"

  verify_signed

  echo "=== stapler validate ==="
  xcrun stapler validate "$APP"

  package_artifacts "$version"
  echo "Done. Install manually if desired — this script does not copy to ~/Applications."
}

# --- resume path: wait on an existing submission, then staple ---
if [[ -n "$EXISTING_SUB" ]]; then
  [[ -d "$APP" ]] || die "app missing for staple resume: $APP"
  echo "Resuming notary submission ${EXISTING_SUB}"
  echo "Notary profile: ${NOTARY_PROFILE}"
  wait_for_notary "$EXISTING_SUB"
  staple_and_verify
  exit 0
fi

# --- build ---
if [[ "${SCOPE_SKIP_BUILD:-0}" != "1" ]]; then
  bash "$ROOT/build.sh" release
fi
[[ -d "$APP" ]] || die "app missing after build: $APP"

VERSION="$(
  /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$APP/Contents/Info.plist" 2>/dev/null \
    || die "could not read CFBundleShortVersionString"
)"
ZIP_SUBMIT="$DIST/ScopeBar-submit.zip"

echo "Release: version=${VERSION}"
echo "Signing identity: ${IDENTITY}"
if [[ "$DO_NOTARIZE" -eq 1 ]]; then
  echo "Mode: notarize (will submit to Apple)"
  echo "Notary profile: ${NOTARY_PROFILE}"
else
  echo "Mode: sign-only (no notary submit)"
fi

# --- strip quarantine / leftover xattrs that confuse Gatekeeper ---
xattr -cr "$APP" 2>/dev/null || true

# --- inside-out codesign (no --deep) ---
# 1) Nested Mach-O / bundles deepest first (none today beyond the main binary).
# 2) Main executable.
# 3) Outer .app (seals Resources/Fonts etc. into the code directory).
sign_one() {
  local path="$1"
  echo "  codesign: $path"
  codesign \
    --force \
    --options runtime \
    --timestamp \
    --sign "$IDENTITY" \
    --entitlements "$ENTITLEMENTS" \
    "$path"
}

echo "Signing (hardened runtime, timestamp)..."
while IFS= read -r -d '' nested; do
  sign_one "$nested"
done < <(
  find "$APP/Contents" \( \
      -name '*.framework' -o \
      -name '*.dylib' -o \
      -name '*.bundle' -o \
      -name '*.xpc' -o \
      -name '*.appex' \
    \) -print0 2>/dev/null | sort -zr
)

MAIN_BIN="$APP/Contents/MacOS/ScopeBar"
[[ -x "$MAIN_BIN" ]] || die "main binary missing: $MAIN_BIN"
sign_one "$MAIN_BIN"
sign_one "$APP"

echo "codesign -dv (summary)..."
codesign -dv --verbose=2 "$APP" 2>&1 | sed -n '1,25p'

if [[ "$DO_NOTARIZE" -eq 0 ]]; then
  verify_signed
  package_artifacts "$VERSION"
  print_notarize_commands "$VERSION"
  echo "Done (sign-only). No notary submission."
  exit 0
fi

# --- zip for notary ---
rm -f "$ZIP_SUBMIT" "$DIST/ScopeBar-${VERSION}.zip" "$DIST/ScopeBar-${VERSION}.dmg"
echo "Zipping for notarization: $ZIP_SUBMIT"
ditto -c -k --keepParent "$APP" "$ZIP_SUBMIT"

echo "Submitting to notarytool (profile=${NOTARY_PROFILE})..."
# Submit without --wait so stdout is clean JSON; we poll separately.
# stderr stays on the terminal for progress. Never print credentials.
SUBMIT_JSON="$(mktemp -t scopebar-notary)"
cleanup() { rm -f "$SUBMIT_JSON"; }
trap cleanup EXIT

if ! xcrun notarytool submit "$ZIP_SUBMIT" \
  --keychain-profile "$NOTARY_PROFILE" \
  --output-format json \
  >"$SUBMIT_JSON"
then
  echo "error: notarytool submit failed" >&2
  grep -E 'status|message|id|error|Error' "$SUBMIT_JSON" >&2 || cat "$SUBMIT_JSON" >&2
  echo "If the keychain profile is missing, restore it with:" >&2
  echo "  xcrun notarytool store-credentials scope-notary --apple-id <Apple ID> --team-id <team>" >&2
  exit 1
fi

SUB_ID="$(
  python3 - "$SUBMIT_JSON" <<'PY'
import json, sys
raw = open(sys.argv[1], encoding="utf-8").read().strip()
# notarytool may print a single object; tolerate trailing noise.
start = raw.find("{")
end = raw.rfind("}")
if start < 0 or end < 0:
    raise SystemExit("no JSON object in notarytool output")
data = json.loads(raw[start : end + 1])
print(data.get("id") or "")
PY
)"
[[ -n "$SUB_ID" ]] || die "could not parse notary submission id"

echo "Submitted id=${SUB_ID}"
wait_for_notary "$SUB_ID"
staple_and_verify
