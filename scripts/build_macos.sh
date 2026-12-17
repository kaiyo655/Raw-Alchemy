#!/bin/bash
# Run with Python 3.13 and Tk in an activated virtual environment on macOS.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin ]]; then
  echo "Building RawAlchemy.app requires macOS." >&2
  exit 1
fi

python -m pip install --only-binary=numba,llvmlite .
python -c 'import tkinter, Metal, objc'
python -m unittest discover -s tests -v

mkdir -p build/icon.iconset
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" icon.png --out "build/icon.iconset/icon_${size}x${size}.png"
  sips -z "$((size * 2))" "$((size * 2))" icon.png --out "build/icon.iconset/icon_${size}x${size}@2x.png"
done
iconutil -c icns build/icon.iconset -o icon.icns
python -m PyInstaller --noconfirm --clean RawAlchemy.spec
test -x dist/RawAlchemy.app/Contents/MacOS/RawAlchemy
plutil -lint dist/RawAlchemy.app/Contents/Info.plist
python scripts/check_macos_launch.py dist/RawAlchemy.app
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
ditto dist/RawAlchemy.app "$stage/RawAlchemy.app"
ln -s /Applications "$stage/Applications"
dmg="dist/RawAlchemy-macOS-$(uname -m).dmg"
# hdiutil can underestimate filesystem overhead when inferring the volume size.
size_kb=$(du -sk "$stage" | cut -f1)
hdiutil create -ov -fs HFS+ -size "$((size_kb / 1024 + 128))m" -format UDZO \
  -volname "Raw Alchemy" -srcfolder "$stage" "$dmg"
hdiutil verify "$dmg"

# Exercise the actual distributed bundle, including its embedded interpreter.
mount="$(mktemp -d)"
hdiutil attach -readonly -nobrowse -mountpoint "$mount" "$dmg"
trap 'hdiutil detach "$mount"; rm -rf "$stage"' EXIT
ditto "$mount/RawAlchemy.app" "$stage/Installed.app"
python scripts/check_macos_launch.py "$stage/Installed.app"
