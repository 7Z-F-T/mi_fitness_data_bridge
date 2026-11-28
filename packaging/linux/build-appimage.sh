#!/usr/bin/env bash
# Build an AppImage from the PyInstaller onedir output.
# Usage: packaging/linux/build-appimage.sh <version> [dist-dir] [output-file]
# Set APPIMAGETOOL to reuse an existing appimagetool binary.
set -euo pipefail

VERSION="${1:?usage: build-appimage.sh <version> [dist-dir] [output-file]}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST_DIR="${2:-$ROOT/dist/mi-fitness-bridge}"
OUTPUT="${3:-$ROOT/mi-fitness-bridge-${VERSION}-linux-x86_64.AppImage}"
ICON="${MI_FITNESS_ICON:-$ROOT/packaging/icons/icon.png}"

if [ ! -x "$DIST_DIR/mi-fitness-bridge" ]; then
  echo "missing executable: $DIST_DIR/mi-fitness-bridge" >&2
  exit 1
fi
for asset in \
  "$ROOT/packaging/linux/AppRun" \
  "$ROOT/packaging/linux/mi-fitness-bridge.desktop" \
  "$ICON"; do
  if [ ! -f "$asset" ]; then
    echo "missing asset: $asset" >&2
    exit 1
  fi
done

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
APPDIR="$WORK/AppDir"
mkdir -p \
  "$APPDIR/usr/bin" \
  "$APPDIR/usr/share/applications" \
  "$APPDIR/usr/share/icons/hicolor/512x512/apps"

cp -a "$DIST_DIR/." "$APPDIR/usr/bin/"
cp "$ROOT/packaging/linux/AppRun" "$APPDIR/AppRun"
chmod +x "$APPDIR/AppRun"
cp "$ROOT/packaging/linux/mi-fitness-bridge.desktop" "$APPDIR/"
cp "$ROOT/packaging/linux/mi-fitness-bridge.desktop" \
  "$APPDIR/usr/share/applications/"
cp "$ICON" "$APPDIR/mi-fitness-bridge.png"
cp "$ICON" "$APPDIR/.DirIcon"
cp "$ICON" "$APPDIR/usr/share/icons/hicolor/512x512/apps/mi-fitness-bridge.png"

APPIMAGETOOL="${APPIMAGETOOL:-}"
if [ -z "$APPIMAGETOOL" ]; then
  APPIMAGETOOL="$WORK/appimagetool"
  URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$URL" -o "$APPIMAGETOOL"
  else
    wget -q "$URL" -O "$APPIMAGETOOL"
  fi
  chmod +x "$APPIMAGETOOL"
fi

mkdir -p "$(dirname "$OUTPUT")"
ARCH=x86_64 "$APPIMAGETOOL" --appimage-extract-and-run "$APPDIR" "$OUTPUT"
chmod +x "$OUTPUT"
echo "built $OUTPUT"
