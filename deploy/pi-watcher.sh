#!/bin/bash
# Checks for new internship listings every few hours on a Raspberry Pi (or any
# Linux computer that stays on). Run it on the Pi, from a copy of the project:
#
#   deploy/pi-watcher.sh              # check every 3 hours
#   HOURS=6 deploy/pi-watcher.sh      # every 6 hours
#   deploy/pi-watcher.sh remove       # stop checking
#
# Needs only Python 3.9+ and cron, which Raspberry Pi OS comes with. Running it
# again replaces the old schedule. What it does is in showcase/watch.py.
set -euo pipefail

cd "$(dirname "$0")/.."
PROJECT="$(pwd)"
HOURS="${HOURS:-3}"
MARK="# internship-watcher"
LOG="$HOME/internship-watcher.log"

if [ "$(uname)" != "Linux" ]; then
  echo "This sets up a Raspberry Pi. On this computer, run: python3 -m showcase.watch" >&2
  exit 1
fi
command -v crontab > /dev/null || { echo "cron isn't installed. Run: sudo apt install cron" >&2; exit 1; }
others="$(crontab -l 2> /dev/null | grep -vF "$MARK" || true)"

if [ "${1:-}" = "remove" ]; then
  printf '%s\n' "$others" | crontab -
  echo "Stopped. Your filters and the log are still there."
  exit 0
fi

case "$HOURS" in 1|2|3|4|6|8|12) ;; *) echo "HOURS can be 1, 2, 3, 4, 6, 8 or 12." >&2; exit 1 ;; esac
case "$PROJECT$LOG" in *%*|*\"*|*\$*|*\`*|*\\*) echo "The folder's path can't contain % \" \$ \` or \\." >&2; exit 1 ;; esac
PYTHON="$(command -v python3)" || { echo "Python 3 isn't installed. Run: sudo apt install python3" >&2; exit 1; }
"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "Python 3.9 or newer is needed." >&2; exit 1; }

"$PYTHON" -m showcase.watch --test      # creates the filters, and proves notifications can be sent

# A random minute, so everyone's Pi doesn't ask at the same moment.
LINE="$((RANDOM % 60)) */$HOURS * * * cd \"$PROJECT\" && \"$PYTHON\" -m showcase.watch >> \"$LOG\" 2>&1 $MARK"
{ [ -z "$others" ] || printf '%s\n' "$others"; echo "$LINE"; } | crontab -

echo "Checking every $HOURS hours. Log: $LOG"
echo "Subscribe to the topic above in the ntfy app, then check right now with: python3 -m showcase.watch"
