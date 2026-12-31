#!/bin/bash
# Internship Showcase.app: what runs when you open it, if it was built with the
# app window (deploy/make-mac-app.sh fills in the folder and port).
#
# It hands over to a copy of Python inside this app, so macOS sees one app:
# this name and icon in the Dock, and in permission questions. Closing the
# window or quitting (Cmd-Q) stops the server. Its output goes to
# ~/Library/Logs/Internship Showcase.log (Console.app shows it).

HERE="$(cd "$(dirname "$0")" && pwd)"
PROJECT="$(dirname "$(dirname "$(dirname "$HERE")")")"   # the folder this app sits in, if that's the project
[ -f "$PROJECT/main.py" ] && [ -d "$PROJECT/showcase" ] || PROJECT="__PROJECT__"

fail() {
  osascript -e 'on run argv' -e 'display alert "Internship Showcase" message (item 1 of argv)' -e 'end run' "$1" > /dev/null
  exit 1
}
[ -f "$PROJECT/main.py" ] || fail "Couldn't find the Internship Showcase folder. Run deploy/make-mac-app.sh again from the project folder."
[ -x "$PROJECT/.venv/bin/python" ] || fail "Python isn't set up in the project folder. See Install in its README."

mkdir -p "$HOME/Library/Logs"
exec >> "$HOME/Library/Logs/Internship Showcase.log" 2>&1 < /dev/null
echo "--- started $(date)"
cd "$PROJECT" || exit 1
export SHOWCASE_APP=1 __PYVENV_LAUNCHER__="$PROJECT/.venv/bin/python"
exec "$HERE/Internship Showcase" main.py --window --port __PORT__
