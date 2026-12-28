#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-2.1.0}"
CLEAN_VERSION="${VERSION#v}"
ARCH_LABEL="${2:-}"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

if [ -z "$ARCH_LABEL" ]; then
  UNAME_ARCH="$(uname -m)"
  if [ "$UNAME_ARCH" = "arm64" ]; then
    ARCH_LABEL="AppleSilicon"
  else
    ARCH_LABEL="Intel"
  fi
fi

cd "$ROOT_DIR"

BUILD_TMP="$SCRIPT_DIR/build"
ICONSET_DIR="$BUILD_TMP/icon.iconset"
ICNS_PATH="$BUILD_TMP/icon.icns"

rm -rf "$ICONSET_DIR" "$ICNS_PATH"
mkdir -p "$ICONSET_DIR"

echo "==> Generating macOS .icns icon from static/icon.png..."
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "static/icon.png" --out "$ICONSET_DIR/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" "static/icon.png" --out "$ICONSET_DIR/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET_DIR" -o "$ICNS_PATH"

export LYRICSYNC_VERSION="$CLEAN_VERSION"
export LYRICSYNC_MAC_ICON="$ICNS_PATH"

PYTHON_BIN="${PYTHON_BIN:-python3}"
echo "==> Building standalone macOS .app bundle with PyInstaller (v${CLEAN_VERSION}, ${ARCH_LABEL})..."
"$PYTHON_BIN" -m PyInstaller --clean --noconfirm "$SCRIPT_DIR/lyricsync.spec"

APP_PATH="$ROOT_DIR/dist/LyricSync Studio.app"
if [ ! -d "$APP_PATH" ]; then
  echo "ERROR: Expected app bundle not found at $APP_PATH" >&2
  exit 1
fi

DMG_STAGE="$BUILD_TMP/dmg-stage"
rm -rf "$DMG_STAGE"
mkdir -p "$DMG_STAGE" "$ROOT_DIR/dist/release"

cp -R "$APP_PATH" "$DMG_STAGE/"
ln -s /Applications "$DMG_STAGE/Applications"

DMG_PATH="$ROOT_DIR/dist/release/LyricSync-Studio-v${CLEAN_VERSION}-macOS-${ARCH_LABEL}.dmg"
rm -f "$DMG_PATH"

echo "==> Creating compressed DMG installer at $DMG_PATH..."
hdiutil create \
  -volname "LyricSync Studio" \
  -srcfolder "$DMG_STAGE" \
  -ov \
  -format UDZO \
  "$DMG_PATH"

ls -lh "$DMG_PATH"
echo "==> macOS DMG ready: $DMG_PATH"
