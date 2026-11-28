#!/usr/bin/env bash
# Build a DMG containing the .app bundle and an Applications shortcut.
# Usage: packaging/macos/build-dmg.sh <version> <arch> [app-path] [output-file]
set -euo pipefail

VERSION="${1:?usage: build-dmg.sh <version> <arch> [app-path] [output-file]}"
ARCH="${2:?usage: build-dmg.sh <version> <arch> [app-path] [output-file]}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP="${3:-$ROOT/dist/Mi Fitness Bridge.app}"
OUTPUT="${4:-$ROOT/mi-fitness-bridge-${VERSION}-macos-${ARCH}.dmg}"

if [ ! -d "$APP" ]; then
  echo "missing app bundle: $APP" >&2
  exit 1
fi
if ! command -v hdiutil >/dev/null 2>&1; then
  echo "hdiutil is required (macOS only)" >&2
  exit 1
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
STAGE="$WORK/dmg"
mkdir -p "$STAGE"
ditto "$APP" "$STAGE/Mi Fitness Bridge.app"
ln -s /Applications "$STAGE/Applications"

mkdir -p "$(dirname "$OUTPUT")"
hdiutil create -volname "Mi Fitness Bridge" -srcfolder "$STAGE" \
  -ov -format UDZO "$OUTPUT"
echo "built $OUTPUT"
