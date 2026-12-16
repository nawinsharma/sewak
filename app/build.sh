#!/bin/sh
# Builds app/build/Sewak.app. Usage: app/build.sh [--debug]
# For now the app uses this folder's Python (.venv), so keep the folder where it is.
set -eu
cd "$(dirname "$0")"
root=$(cd .. && pwd)
app=build/Sewak.app
flags="-O"
[ "${1:-}" = "--debug" ] && flags="-Onone -D DEBUG"

(cd "$root" && uv sync -q --all-extras)
rm -rf "$app"
mkdir -p "$app/Contents/MacOS"
# shellcheck disable=SC2086
swiftc $flags -swift-version 5 -target "$(uname -m)-apple-macosx14.0" Sources/*.swift -o "$app/Contents/MacOS/Sewak"

cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>app.sewak.mac</string>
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
echo "Built $PWD/$app"
