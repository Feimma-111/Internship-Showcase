#!/bin/bash
# Double-click this file in Finder to open Internship Showcase.
# A Terminal window opens to run the server; close it (or press Ctrl-C) to stop.

cd "$(dirname "$0")" || exit 1
URL="http://127.0.0.1:8100"

# Already running? Just open the browser. (Checks that it's this app answering,
# not another program on the same port.)
if curl -sf -m 1 "$URL/api/meta" 2> /dev/null | grep -q '"contact_kinds"'; then
  open "$URL"
  exit 0
fi

if [ ! -x .venv/bin/python ]; then
  echo "Setup needed: run  python3.15 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt"
  read -r -p "Press Enter to close."
  exit 1
fi

if [ ! -d frontend/dist ]; then
  export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
  if ! command -v npm > /dev/null; then
    echo "Building the website needs Node.js, which isn't installed. Get it from https://nodejs.org, then try again."
    read -r -p "Press Enter to close."
    exit 1
  fi
  echo "Building the website (first run only)..."
  install="install"
  [ -f frontend/package-lock.json ] && install="ci"   # exactly the versions in the lock file
  (cd frontend && npm "$install" --no-fund --no-audit && npm run build) || {
    read -r -p "Build failed. Press Enter to close."
    exit 1
  }
fi

.venv/bin/python main.py --open || read -r -p "Server exited with an error. Press Enter to close."
