#!/usr/bin/env bash
# Developer ID sign + notarize + staple ScopeBar.app (Beqa's Mac only).
# Credentials live in the login keychain — never printed or committed.
#
# Env (optional):
#   SCOPE_SIGN_IDENTITY      default: Developer ID Application: Beqa Ksovreli (G7ZW265P54)
#   SCOPE_NOTARY_PROFILE     default: scope-notary
#   SCOPE_BAR_DIST           default: macos/dist
#   SCOPE_NOTARY_SUBMISSION  if set, skip build/sign/submit and wait/staple this id
#   SCOPE_SKIP_BUILD         if 1, reuse existing dist/ScopeBar.app (re-sign only)
#
# Does not install to ~/Applications, tag, release, or push the tap.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
DIST="${SCOPE_BAR_DIST:-$ROOT/dist}"
APP="$DIST/ScopeBar.app"
ENTITLEMENTS="$ROOT/ScopeBar.entitlements"
IDENTITY="${SCOPE_SIGN_IDENTITY:-Developer ID Application: Beqa Ksovreli (G7ZW265P54)}"
NOTARY_PROFILE="${SCOPE_NOTARY_PROFILE:-scope-notary}"
EXISTING_SUB="${SCOPE_NOTARY_SUBMISSION:-}"

die() { echo "error: $*" >&2; exit 1; }

[[ -f "$ENTITLEMENTS" ]] || die "missing entitlements at $ENTITLEMENTS"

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

staple_and_verify() {
  local version zip_out sha
  version="$(
    /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$APP/Contents/Info.plist" 2>/dev/null \
      || die "could not read CFBundleShortVersionString"
  )"
  zip_out="$DIST/ScopeBar-${version}.zip"

  echo "Stapling…"
  xcrun stapler staple "$APP"

  echo "=== codesign --verify ==="
  codesign --verify --deep --strict --verbose=2 "$APP"

  echo "=== spctl -a -vvv -t exec ==="
  spctl -a -vvv -t exec "$APP"

  echo "=== stapler validate ==="
  xcrun stapler validate "$APP"

  echo "Writing stapled zip: $zip_out"
  rm -f "$zip_out"
  ditto -c -k --keepParent "$APP" "$zip_out"
  rm -f "$DIST/ScopeBar-submit.zip"

  sha="$(shasum -a 256 "$zip_out" | awk '{print $1}')"
  echo "=== artifact ==="
  echo "zip: $zip_out"
  echo "sha256: $sha"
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
echo "Notary profile: ${NOTARY_PROFILE}"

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

# --- zip for notary ---
rm -f "$ZIP_SUBMIT" "$DIST/ScopeBar-${VERSION}.zip"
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
