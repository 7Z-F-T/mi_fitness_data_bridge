#!/usr/bin/env bash
# Build a Debian package from the PyInstaller onedir output.
# Usage: packaging/linux/build-deb.sh <version> [dist-dir] [output-dir]
set -euo pipefail

VERSION="${1:?usage: build-deb.sh <version> [dist-dir] [output-dir]}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST_DIR="${2:-$ROOT/dist/mi-fitness-bridge}"
OUTPUT_DIR="${3:-$ROOT}"
ICON="${MI_FITNESS_ICON:-$ROOT/packaging/icons/icon.png}"

if [ ! -x "$DIST_DIR/mi-fitness-bridge" ]; then
  echo "missing executable: $DIST_DIR/mi-fitness-bridge" >&2
  exit 1
fi
for asset in \
  "$ROOT/packaging/linux/deb-control.in" \
  "$ROOT/packaging/linux/mi-fitness-bridge.desktop" \
  "$ICON"; do
  if [ ! -f "$asset" ]; then
    echo "missing asset: $asset" >&2
    exit 1
  fi
done
if ! command -v dpkg-deb >/dev/null 2>&1; then
  echo "dpkg-deb is required" >&2
  exit 1
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
STAGE="$WORK/root"
mkdir -p \
  "$STAGE/DEBIAN" \
  "$STAGE/opt/mi-fitness-bridge" \
  "$STAGE/usr/bin" \
  "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/icons/hicolor/512x512/apps"

cp -a "$DIST_DIR/." "$STAGE/opt/mi-fitness-bridge/"
ln -s /opt/mi-fitness-bridge/mi-fitness-bridge "$STAGE/usr/bin/mi-fitness-bridge"
cp "$ROOT/packaging/linux/mi-fitness-bridge.desktop" \
  "$STAGE/usr/share/applications/"
cp "$ICON" "$STAGE/usr/share/icons/hicolor/512x512/apps/mi-fitness-bridge.png"
sed "s|@VERSION@|$VERSION|g" "$ROOT/packaging/linux/deb-control.in" \
  > "$STAGE/DEBIAN/control"
chmod 0644 "$STAGE/DEBIAN/control"

mkdir -p "$OUTPUT_DIR"
OUTPUT="$OUTPUT_DIR/mi-fitness-bridge-${VERSION}-linux-amd64.deb"
dpkg-deb --build --root-owner-group "$STAGE" "$OUTPUT"
dpkg-deb --info "$OUTPUT"
echo "built $OUTPUT"
