#!/bin/sh
# Builds app/build/Sewak.app. Usage: app/build.sh [--debug]
# For now the app uses this folder's Python (.venv), so keep the folder where it is.
set -eu
cd "$(dirname "$0")"
root=$(cd .. && pwd)
app=build/Sewak.app
flags="-O" id=app.sewak.mac
# a separate identity, so a test build never disturbs the real app's permissions
[ "${1:-}" = "--debug" ] && flags="-Onone -D DEBUG" id=app.sewak.mac.debug

(cd "$root" && uv sync -q --all-extras)
rm -rf "$app"
mkdir -p "$app/Contents/MacOS"
# shellcheck disable=SC2086
swiftc $flags -swift-version 5 -target "$(uname -m)-apple-macosx14.0" Sources/*.swift -o "$app/Contents/MacOS/Sewak"

cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>$id</string>
  <key>CFBundleName</key><string>Sewak</string>
  <key>CFBundleExecutable</key><string>Sewak</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
  <key>SewakPython</key><string>$root/.venv/bin/python</string>
</dict></plist>
PLIST
plutil -lint -s "$app/Contents/Info.plist"
codesign --force --sign "${CODESIGN_IDENTITY:--}" "$app"
if [ -z "${CODESIGN_IDENTITY:-}" ]; then
  # macOS ties permissions to this exact build. Old entries would still look switched on
  # in System Settings without working, so clear them (only Sewak's).
  for service in ScreenCapture Accessibility ListenEvent; do tccutil reset "$service" "$id" >/dev/null 2>&1 || true; done
  echo "Allow Sewak's permissions again from its menu: this is a new build."
fi
echo "Built $PWD/$app"
