# Scope Guard — macOS menu bar (Phase 6d)

SwiftUI `MenuBarExtra` app (macOS **13+**). **Build only on Beqa’s Mac** — the homelab does not compile Swift.

## Layout

| Path | Role |
| --- | --- |
| `ScopeBar/` | SwiftPM package (`ScopeBarCore` + `ScopeBar` executable) |
| `build.sh` | `swift build` → `dist/ScopeBar.app` + ad-hoc `codesign -s -` |
| `release.sh` | Developer ID sign (hardened runtime) → zip+dmg; `--notarize` opt-in for Apple submit |
| `ScopeBar.entitlements` | Minimal entitlements for release signing |
| `run.sh` | Build if needed, then `open` the `.app` |
| `ScopeBar/AppIcon.icns` | App icon (Finder/DMG); regenerate via `ScopeBar/scripts/make_app_icon.py` |

`Info.plist` sets `LSUIElement=true` (menu-bar agent, no Dock icon) and
`CFBundleIconFile`/`CFBundleIconName`=`AppIcon` for Finder/DMG/cask.

## Mac commands

```bash
# Build .app (release)
bash macos/build.sh

# Debug build
bash macos/build.sh debug

# Launch
bash macos/run.sh
# or: open macos/dist/ScopeBar.app

# Unit tests (JSONL parser + knight state)
cd macos/ScopeBar && swift test

# Developer ID sign only (default — no Apple notary submit)
bash macos/release.sh --sign-only
# Full notarize + staple (Beqa only when publishing downloads)
bash macos/release.sh --notarize
# SCOPE_SIGN_IDENTITY='…' SCOPE_NOTARY_PROFILE='…' bash macos/release.sh --notarize
```

Requires: Xcode 15+ / CLT with **Swift 5.9+**, and `scope` on PATH (or `SCOPE_CLI`).
Release signing requires `SCOPE_SIGN_IDENTITY` (Developer ID Application).
Notarization additionally requires `SCOPE_NOTARY_PROFILE` (local `notarytool`
keychain profile). Credentials, Team IDs, and profile names stay on the signing
Mac — never commit them. See [`docs/RELEASING.md`](../docs/RELEASING.md).

## Behaviour

- Read-only: tails `~/.scope/logs/activity.jsonl`, runs `scope doctor --json`
- Knight moods: idle / allow / block / severity flash / inactive (doctor INACTIVE)
- Popover: severity counts, recent medium+, agent status, quick actions
- Notifications: high/severe only (MEDIUM = no banner), **coalesced** into one replaceable alert (stable id + menu-bar badge until popover key-window / notification click); pause toggle
- Agents: pills mirror `scope doctor --json` `agents` (every shipped adapter + status) — not a hardcoded trio
- **Start at login** via `SMAppService` (dock menu toggle reflects `mainApp.status`)
- CLI contract (`docs/design/DISTRIBUTION.md`): `--register-login-item`,
  `--unregister-login-item`, `--quit`; optional `scopebar://` URL scheme
- Single instance: a second `open -na` forwards flags via
  `DistributedNotificationCenter` and exits (one menu bar icon)
- Reads `~/.scope/install.json` for CLI path + version; subtle **Update available**
  hint when stamp version ≠ `CFBundleShortVersionString`
- `build.sh` sets plist version from repo `pyproject.toml` (shared semver)

Sprite frames live in `ScopeBarCore/KnightSprite.swift` — 6c PNG sheets load via `loadPNGSheet`.
