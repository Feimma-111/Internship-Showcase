#!/bin/bash
# Builds "Internship Showcase.app" in the project folder: a Mac app with the
# rising-line icon that you open like any other (double-click it, keep it in the
# Dock, or add it to Login Items) instead of running Internship Showcase.command.
# Its icon is deploy/mac-icon.svg.
#
# With requirements-mac.txt installed, the app has its own window
# (deploy/mac-window-app.c). Without it, it opens your browser
# (deploy/mac-app.applescript).
#
#   deploy/make-mac-app.sh                 # build it
#   PORT=8101 deploy/make-mac-app.sh       # a server on another port
#   APP=/some/where.app deploy/make-mac-app.sh
#   BROWSER=1 deploy/make-mac-app.sh       # open the browser even if the window is available
#
# Run it again after moving the project folder, after installing
# requirements-mac.txt or a new Python, or after changing any of those files.
# Uses only tools that come with macOS (QuickLook, sips, iconutil, osacompile,
# codesign).
set -euo pipefail

cd "$(dirname "$0")/.."
PROJECT="$(pwd)"
PORT="${PORT:-8100}"
APP="${APP:-$PROJECT/Internship Showcase.app}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

case "$PROJECT" in
  *\"*|*\\*|*\|*|*\&*|*\$*|*\`*) echo "The project folder's path can't contain \", \\, |, &, \$ or \` (it goes into the app's script)." >&2; exit 1 ;;
esac

echo "Drawing the icon..."
qlmanage -t -s 1024 -o "$WORK" deploy/mac-icon.svg > /dev/null 2>&1
PNG="$WORK/mac-icon.svg.png"
[ -f "$PNG" ] || { echo "Couldn't render deploy/mac-icon.svg" >&2; exit 1; }
ICONSET="$WORK/AppIcon.iconset"
mkdir "$ICONSET"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "$PNG" --out "$ICONSET/icon_${size}x${size}.png" > /dev/null
  double=$((size * 2))
  sips -z "$double" "$double" "$PNG" --out "$ICONSET/icon_${size}x${size}@2x.png" > /dev/null
done
iconutil -c icns "$ICONSET" -o "$WORK/applet.icns"

# The app window needs pywebview, a normal (python.org or Homebrew) Python, and
# Apple's command line tools (which git on a Mac comes with) to compile it.
PYTHON=""
if [ -z "${BROWSER:-}" ] && .venv/bin/python -c "import webview" 2> /dev/null; then
  PYTHON="$(.venv/bin/python -c 'import sys, sysconfig; print(sys.base_prefix + "/" + (sysconfig.get_config_var("PYTHONFRAMEWORK") or "-"))')"
  if [ ! -f "$PYTHON" ]; then
    echo "This Python can't run inside an app, so the app will open your browser."; PYTHON=""
  elif ! xcode-select -p > /dev/null 2>&1; then
    echo "The app window needs Apple's command line tools (xcode-select --install), so the app will open your browser."; PYTHON=""
  fi
fi

if [ -n "$PYTHON" ]; then
  echo "Building the app, with its own window..."
  rm -rf "$APP"
  mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
  cp "$WORK/applet.icns" "$APP/Contents/Resources/AppIcon.icns"
  sed -e "s|__PROJECT__|$PROJECT|g" -e "s|__PYTHON__|$PYTHON|g" -e "s|__PORT__|$PORT|g" \
    deploy/mac-window-app.c > "$WORK/app.c"
  cc -O1 -Wall -o "$APP/Contents/MacOS/Internship Showcase" "$WORK/app.c" -framework CoreFoundation
  cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Internship Showcase</string>
  <key>CFBundleIdentifier</key><string>local.internship-showcase</string>
  <key>CFBundleExecutable</key><string>Internship Showcase</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
  <key>NSDownloadsFolderUsageDescription</key><string>To import the newest Simplify export from your Downloads folder.</string>
</dict></plist>
PLIST
  codesign --force --sign - "$APP" 2> /dev/null
  touch "$APP"
  echo "Done: $APP"
  echo "Double-click it, or drag it to the Dock. Closing its window stops the server."
  exit 0
fi

echo "Building the app..."
sed -e "s|__PROJECT__|$PROJECT|g" -e "s|__PORT__|$PORT|g" deploy/mac-app.applescript > "$WORK/app.applescript"
rm -rf "$APP"
osacompile -s -o "$APP" "$WORK/app.applescript"   # -s: stays open (in the Dock) while the server runs

# Our icon instead of the script icon. Newer macOS also puts one in Assets.car,
# named by CFBundleIconName, which would win, so drop both.
cp "$WORK/applet.icns" "$APP/Contents/Resources/applet.icns"
rm -f "$APP/Contents/Resources/Assets.car"
PLIST="$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Delete :CFBundleIconName" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Set :CFBundleName Internship Showcase" "$PLIST" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Add :CFBundleName string Internship Showcase" "$PLIST"
/usr/libexec/PlistBuddy -c "Add :CFBundleIdentifier string local.internship-showcase" "$PLIST" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier local.internship-showcase" "$PLIST"

# Changing files inside the app breaks osacompile's signature; sign it again
# (ad hoc: fine for an app you built on this Mac).
codesign --force --deep --sign - "$APP" 2> /dev/null
touch "$APP"   # so Finder picks up the new icon

echo "Done: $APP"
echo "Double-click it, or drag it to the Dock. Quitting it stops the server it started."
