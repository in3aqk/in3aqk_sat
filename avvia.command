#!/bin/zsh
# Doppio clic per avviare; la prima volta prepara l'ambiente Python.
cd "$(dirname "$0")" || exit 1
if [ ! -f .venv/pronto ]; then
  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && touch .venv/pronto || exit 1
fi
exec .venv/bin/python app.py
