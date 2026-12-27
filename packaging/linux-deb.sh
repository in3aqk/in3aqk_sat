#!/bin/sh
# Crea il pacchetto .deb da dist/in3aqk_sat (Debian, Ubuntu, Mint, a 64 bit)
set -e
VER="$1"
R=build/deb
rm -rf "$R"
mkdir -p "$R/DEBIAN" "$R/opt" "$R/usr/bin" "$R/usr/share/applications"
cp -r dist/in3aqk_sat "$R/opt/in3aqk_sat"
ln -s /opt/in3aqk_sat/in3aqk_sat "$R/usr/bin/in3aqk_sat"
I="$R/usr/share/icons/hicolor/512x512/apps"
mkdir -p "$I"
cp data/icon.png "$I/in3aqk_sat.png"
cat > "$R/usr/share/applications/in3aqk_sat.desktop" <<D
[Desktop Entry]
Type=Application
Name=IN3AQK Sat
Comment=Amateur radio satellite pass prediction
Comment[it]=Previsione passaggi satelliti radioamatoriali
Exec=/opt/in3aqk_sat/in3aqk_sat
Icon=in3aqk_sat
Terminal=false
Categories=HamRadio;Science;
D
mkdir -p "$R/usr/share/doc/in3aqk-sat"
cp LICENSE "$R/usr/share/doc/in3aqk-sat/copyright"
cat > "$R/DEBIAN/control" <<D
Package: in3aqk-sat
Version: $VER
Architecture: amd64
Maintainer: IN3AQK <in3aqk@users.noreply.github.com>
Depends: libc6, libgl1, libegl1, libxcb-cursor0, libxkbcommon-x11-0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0, libxcb-xinerama0, libdbus-1-3, libfontconfig1
Section: hamradio
Priority: optional
Description: Amateur radio satellite pass prediction
 Shows the most active satellites according to AMSAT and the passes workable from the station.
D
dpkg-deb --build --root-owner-group "$R" "dist/in3aqk_sat-$VER-linux-amd64.deb"
