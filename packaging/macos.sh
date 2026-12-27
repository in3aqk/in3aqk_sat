#!/bin/sh
# Crea "dist/IN3AQK Sat.app" per questo Mac (prima va eseguito avvia.command almeno una volta)
set -e
cd "$(dirname "$0")/.."
.venv/bin/pip install -q pyinstaller
.venv/bin/pyinstaller --noconfirm --log-level WARN --windowed --name "IN3AQK Sat" --icon packaging/icon.icns \
  --osx-bundle-identifier it.in3aqk.sat --add-data "data:data" --collect-data certifi app.py
