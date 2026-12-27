#!/bin/sh
# Crea "dist/IN3AQK Sat.app" per questo Mac; con una versione come argomento crea anche il .dmg.
# Usa .venv se c'e' (avvia.command la prepara), altrimenti il Python del sistema.
set -e
cd "$(dirname "$0")/.."
[ -d .venv ] && PATH="$PWD/.venv/bin:$PATH"
VER="$1"
APP="dist/IN3AQK Sat.app"
python3 -m pip install -q pyinstaller
python3 -m PyInstaller --noconfirm --log-level WARN --windowed --name "IN3AQK Sat" --icon packaging/icon.icns \
  --osx-bundle-identifier it.in3aqk.sat --add-data "data:data" --collect-data certifi app.py
[ -n "$VER" ] || exit 0

plutil -replace CFBundleShortVersionString -string "$VER" "$APP/Contents/Info.plist"
plutil -replace CFBundleVersion -string "$VER" "$APP/Contents/Info.plist"
plutil -replace NSLocalNetworkUsageDescription -string "Used only to turn on your PC with Wake-on-LAN." "$APP/Contents/Info.plist"
codesign --force --deep --sign - "$APP"      # la modifica dell'Info.plist invalida la firma locale
codesign --verify --deep --strict "$APP"
D=build/dmg
rm -rf "$D"
mkdir -p "$D"
ditto "$APP" "$D/IN3AQK Sat.app"
ln -s /Applications "$D/Applications"
cp LICENSE "$D/LICENSE.txt"
case "$(uname -m)" in arm64) CPU=apple-silicon ;; *) CPU=intel ;; esac
OUT="dist/in3aqk_sat-$VER-macos-$CPU.dmg"
for n in 1 2 3; do      # hdiutil a volte trova il volume occupato
  hdiutil create -quiet -volname "IN3AQK Sat" -srcfolder "$D" -format UDZO -ov "$OUT" && break
  [ $n = 3 ] && exit 1
  sleep 5
done
echo "$OUT"
