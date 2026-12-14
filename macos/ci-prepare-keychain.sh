#!/usr/bin/env bash
# Prepare the login keychain for non-interactive Developer ID codesign / notarytool
# on the self-hosted Mac runner. Credentials stay in the keychain.
#
# Optional env:
#   SCOPE_KEYCHAIN_PASSWORD  login keychain password — unlocks and grants the
#                            codesign partition list (needed when the Actions
#                            runner cannot click "Allow" on keychain prompts).
#   SCOPE_KEYCHAIN           override path to the keychain file
#
# Never prints the password. Safe to re-run.
set -euo pipefail

die() { echo "error: $*" >&2; exit 1; }

KC="${SCOPE_KEYCHAIN:-}"
if [[ -z "$KC" ]]; then
  if [[ -f "${HOME}/Library/Keychains/login.keychain-db" ]]; then
    KC="${HOME}/Library/Keychains/login.keychain-db"
  elif [[ -f "${HOME}/Library/Keychains/login.keychain" ]]; then
    KC="${HOME}/Library/Keychains/login.keychain"
  else
    die "login keychain not found under ${HOME}/Library/Keychains"
  fi
fi

echo "Using keychain: ${KC}"
security list-keychains -d user -s "$KC"
security default-keychain -d user -s "$KC"

unlock_with() {
  local pass="$1"
  security unlock-keychain -p "$pass" "$KC"
  # Allow codesign/notarytool to use private keys without a GUI prompt.
  security set-key-partition-list \
    -S apple-tool:,apple:,codesign: \
    -s -k "$pass" \
    "$KC" >/dev/null
}

need_acl_help() {
  cat >&2 <<'EOF'
error: Developer ID codesign is not usable non-interactively from the Actions runner
(typical macOS error: errSecInternalComponent).

Fix (pick one), then re-run Private Homebrew Release:

1) Repo secret (preferred for CI):
   Add SCOPE_KEYCHAIN_PASSWORD = your Mac login keychain password
   (Settings → Secrets and variables → Actions). Never commit it.
   The workflow unlocks the keychain and runs set-key-partition-list.

2) One-time on the Mac (Terminal, while logged in as the runner user):
   security set-key-partition-list \
     -S apple-tool:,apple:,codesign: \
     -s -k "$LOGIN_PASSWORD" \
     ~/Library/Keychains/login.keychain-db
EOF
}

prompt_password_gui() {
  # Shows a dialog on the Mac desktop (Aqua session). Never echoes the password.
  osascript <<'APPLESCRIPT' 2>/dev/null
tell application "System Events"
  activate
  set dlg to display dialog "Scope CI needs your login keychain password once so GitHub Actions can Developer ID–sign ScopeBar. Used only to unlock the keychain and set the codesign ACL — never printed or uploaded." with title "Scope CI keychain" default answer "" with hidden answer buttons {"Cancel", "OK"} default button "OK" giving up after 600
  if gave up of dlg then error "timed out"
  if button returned of dlg is "OK" then return text returned of dlg
  error "cancelled"
end tell
APPLESCRIPT
}

if [[ -n "${SCOPE_KEYCHAIN_PASSWORD:-}" ]]; then
  unlock_with "$SCOPE_KEYCHAIN_PASSWORD"
  echo "Login keychain unlocked; codesign partition list updated"
elif security unlock-keychain -p "" "$KC" 2>/dev/null; then
  echo "Login keychain unlocked with empty password"
elif security show-keychain-info "$KC" >/dev/null 2>&1; then
  echo "Login keychain already unlocked"
else
  echo "Login keychain locked; trying desktop password prompt…"
  if PASS="$(prompt_password_gui)"; then
    unlock_with "$PASS"
    unset PASS
    echo "Login keychain unlocked via desktop prompt; codesign partition list updated"
  else
    need_acl_help
    exit 1
  fi
fi

# Probe: unlocked keychain is not enough if the private-key ACL still prompts.
IDENTITY="${SCOPE_SIGN_IDENTITY:-}"
if [[ -z "$IDENTITY" ]]; then
  IDENTITY="$(
    security find-identity -v -p codesigning 2>/dev/null \
      | awk -F'"' '/Developer ID Application/{print $2; exit}'
  )"
fi
if [[ -n "$IDENTITY" ]]; then
  PROBE="$(mktemp -t scope-codesign-probe)"
  cleanup_probe() { rm -f "$PROBE"; }
  trap cleanup_probe EXIT
  printf 'scope-codesign-probe\n' >"$PROBE"
  if ! codesign --force --sign "$IDENTITY" --timestamp "$PROBE" >/dev/null 2>&1; then
    echo "codesign probe failed; trying desktop password prompt for partition ACL…"
    if PASS="$(prompt_password_gui)"; then
      unlock_with "$PASS"
      unset PASS
      if ! codesign --force --sign "$IDENTITY" --timestamp "$PROBE" >/dev/null 2>&1; then
        need_acl_help
        exit 1
      fi
    else
      need_acl_help
      exit 1
    fi
  fi
  cleanup_probe
  trap - EXIT
  echo "codesign probe ok (${IDENTITY})"
fi

security show-keychain-info "$KC" 2>&1 | sed -n '1,3p' || true
