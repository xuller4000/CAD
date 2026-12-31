#!/bin/bash
# Urheber: Tristan Glas, © 2026
# Richtet Myzel auf dem Mac zum Entwickeln ein: Quelltext holen, eigene Python-Umgebung, kurzer Test. Danach übernimmt Claude den Ordner.
# Aufruf: bash mac_lokal.sh [Ordner]. Ohne Angabe ~/Myzel-Entwicklung. Lässt sich gefahrlos wiederholen, eigene Änderungen bleiben stehen.
set -euo pipefail
ORDNER="${1:-$HOME/Myzel-Entwicklung}"
ZWEIG="claude/lucid-turing-ccirmk"
sag() { printf '\n\033[1m%s\033[0m\n' "$1"; }

if ! git --version >/dev/null 2>&1; then
  sag "Es fehlt git. Im Fenster, das gleich aufgeht, auf „Installieren“ klicken und dieses Skript danach noch einmal starten."
  xcode-select --install || true
  exit 1
fi

if [ -d "$ORDNER/.git" ]; then
  sag "Quelltext auf den neuesten Stand bringen"
  git -C "$ORDNER" fetch -q origin "$ZWEIG"
  if [ -z "$(git -C "$ORDNER" status --porcelain --untracked-files=no)" ]; then
    git -C "$ORDNER" checkout -q "$ZWEIG" && git -C "$ORDNER" merge -q --ff-only "origin/$ZWEIG"
  else
    echo "Hier liegen eigene Änderungen, der Quelltext bleibt, wie er ist."
  fi
else
  sag "Quelltext holen nach $ORDNER"
  git clone -q --branch "$ZWEIG" https://github.com/xuller4000/CAD.git "$ORDNER"
fi
cd "$ORDNER"

PY=""
for p in python3.13 python3.12 /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 /Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13 /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12; do
  if command -v "$p" >/dev/null 2>&1; then PY="$p"; break; fi
done
if [ -z "$PY" ] && command -v brew >/dev/null 2>&1; then
  sag "Python 3.13 installieren"
  brew install python@3.13
  PY="$(brew --prefix)/bin/python3.13"
fi
if [ -z "$PY" ]; then
  sag "Es fehlt Python. Bitte von https://www.python.org/downloads/macos/ Version 3.13 laden, installieren und dieses Skript noch einmal starten."
  exit 1
fi
if [ "$(uname -s)" = Darwin ] && [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ] && [ "$("$PY" -c 'import platform; print(platform.machine())')" != arm64 ]; then
  sag "Dieses Python ist für Intel gebaut und rechnet auf deinem Apple-Chip viel langsamer. Bitte die aktuelle Version von https://www.python.org/downloads/macos/ installieren."
  exit 1
fi

sag "Rechenpakete installieren (beim ersten Mal ein paar Minuten)"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r paket/requirements.txt pytest

sag "Kurzer Test"
.venv/bin/python -m pytest -q tests/test_knicken.py tests/test_werkstoffe.py

sag "Fertig eingerichtet: $ORDNER"
if command -v claude >/dev/null 2>&1; then
  echo "Jetzt gibt dieses Fenster den Ordner für Claude frei. Offen lassen, solange gearbeitet wird; beenden mit ctrl-C."
  exec caffeinate -i claude remote-control
fi
echo "Letzter Schritt: in der Claude-App unter Einstellungen, Claude Code, Remote Control diesen Ordner auswählen."
