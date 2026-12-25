#!/bin/bash
# Builds "3MF to Adventurer 3.app" on a Mac. Run from the 3mf-translator folder:
#   bash mac/build_app.sh [destination folder, default ~/Applications]
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
dest="${1:-$HOME/Applications}"
app="$dest/3MF to Adventurer 3.app"
mkdir -p "$dest"
build="$(mktemp -d)/3MF to Adventurer 3.app"   # osacompile picks the output type from the .app ending
osacompile -o "$build" "$here/mac/droplet.applescript"
mkdir -p "$build/Contents/Resources"
rsync -a --exclude '__pycache__' "$here/a3translate" "$build/Contents/Resources/"
# accept .3mf drops
/usr/libexec/PlistBuddy -c "Delete :CFBundleDocumentTypes" "$build/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes array" \
  -c "Add :CFBundleDocumentTypes:0 dict" \
  -c "Add :CFBundleDocumentTypes:0:CFBundleTypeName string 3MF model" \
  -c "Add :CFBundleDocumentTypes:0:CFBundleTypeRole string Viewer" \
  -c "Add :CFBundleDocumentTypes:0:CFBundleTypeExtensions array" \
  -c "Add :CFBundleDocumentTypes:0:CFBundleTypeExtensions:0 string 3mf" \
  -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes array" \
  -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes:0 string public.data" \
  "$build/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier local.3mf-to-adventurer3" "$build/Contents/Info.plist" 2>/dev/null || \
  /usr/libexec/PlistBuddy -c "Add :CFBundleIdentifier string local.3mf-to-adventurer3" "$build/Contents/Info.plist"
# icon
if [ -f "$here/mac/icon_1024.png" ]; then
  tmp="$(mktemp -d)"; set_dir="$tmp/applet.iconset"; mkdir "$set_dir"
  for s in 16 32 64 128 256 512; do
    sips -z $s $s "$here/mac/icon_1024.png" --out "$set_dir/icon_${s}x${s}.png" >/dev/null
    d=$((s*2)); sips -z $d $d "$here/mac/icon_1024.png" --out "$set_dir/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$set_dir" -o "$build/Contents/Resources/applet.icns"
  rm -rf "$tmp"
fi
codesign --force --deep -s - "$build" 2>/dev/null || true
rm -rf "$app"; mv "$build" "$app"
touch "$app"
echo "Built: $app"
