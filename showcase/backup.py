"""Backups of the database, kept in a ``backups`` folder beside it.

Two kinds are made by themselves:

    <name>-daily-2026-12-29.db              the first time the app is used each day
    <name>-upgrade-2026-12-29-101500.db     before an older database is upgraded

Each is copied with SQLite's own backup, so it's complete even while the app
is running, and checked before it counts. The newest 30 daily and 10 upgrade
copies are kept.

    python -m showcase.backup                    make a copy now and list them all
    python -m showcase.backup --restore <file>   put one back (your current data is copied first)
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

from .paths import database_path

KEEP = {"daily": 30, "upgrade": 10}   # "manual" copies are never deleted

_lock = threading.Lock()
_last_daily: Dict[str, date] = {}     # when each database was last looked at, to skip the work on most requests


class BackupError(Exception):
    """The copy couldn't be made or is damaged; the message says why, in words."""


def make_private(path: Path) -> None:
    """Readable by you only. (Windows already keeps app data to its user.)"""
    if os.name == "posix":
        try:
            if path.stat().st_mode & 0o077:
                path.chmod(0o700 if path.is_dir() else 0o600)
        except OSError:
            pass   # someone else's file or a disk without permissions: still usable


def folder_for(database: str) -> Path:
    return Path(database).parent / "backups"


def list_backups(database: str, kind: str = "") -> List[Path]:
    """This database's backups, oldest first."""
    folder = folder_for(database)
    if not folder.is_dir():
        return []
    name = re.compile(rf"{re.escape(Path(database).stem)}-({kind or 'daily|upgrade|manual'})-(\d[\d-]*)\.db")
    found = [(m[2], p) for p in folder.iterdir() if (m := name.fullmatch(p.name))]
    return [p for _, p in sorted(found)]


def check(path: Path) -> None:
    """Raise BackupError unless ``path`` is an undamaged database of this app."""
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            result = db.execute("PRAGMA integrity_check").fetchone()[0]
            ours = db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'applications'").fetchone()
    except sqlite3.Error as exc:
        raise BackupError(f"{path.name} isn't a readable database ({exc})") from exc
    if result != "ok":
        raise BackupError(f"{path.name} is damaged ({result})")
    if not ours:
        raise BackupError(f"{path.name} isn't an Internship Showcase database")


def create(database: str, kind: str, stamp: str) -> Path:
    """Copy the database, check the copy, then drop the oldest of its kind."""
    folder = folder_for(database)
    target = folder / f"{Path(database).stem}-{kind}-{stamp}.db"
    temporary: Optional[Path] = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        make_private(folder)
        handle, name = tempfile.mkstemp(suffix=".partial", dir=folder)   # created readable by you only
        os.close(handle)
        temporary = Path(name)
        with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as source, \
                closing(sqlite3.connect(temporary)) as copy:
            source.backup(copy)
        check(temporary)
        os.replace(temporary, target)   # only a finished, checked copy gets the real name
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(f"couldn't back up {database} ({exc})") from exc
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    if kind in KEEP:
        for old in list_backups(database, kind)[:-KEEP[kind]]:
            try:
                old.unlink()
            except OSError:
                pass   # in use or already gone; the next backup tries again
    return target


def daily(database: str, today: Optional[date] = None) -> None:
    """Make today's copy if there isn't one. A failure is reported in the
    server's output but never stops the app."""
    today = today or date.today()
    if _last_daily.get(database) == today or not Path(database).is_file():
        return
    with _lock:
        if _last_daily.get(database) == today:
            return
        _last_daily[database] = today
        if (folder_for(database) / f"{Path(database).stem}-daily-{today.isoformat()}.db").exists():
            return
        try:
            create(database, "daily", today.isoformat())
        except BackupError as exc:
            print(f"Today's backup failed: {exc}", file=sys.stderr)


def before_upgrade(database: str) -> Path:
    return create(database, "upgrade", _stamp())


def restore(database: str, backup: Path) -> Optional[Path]:
    """Replace the database's contents with a backup's. Returns the copy made
    of what was there before, if there was anything."""
    if not backup.is_file():
        raise BackupError(f"there's no file at {backup}")
    check(backup)
    previous = create(database, "manual", _stamp()) if Path(database).is_file() else None
    try:
        Path(database).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(backup.resolve().as_uri() + "?mode=ro", uri=True)) as source, \
                closing(sqlite3.connect(database, timeout=10)) as live:
            source.backup(live)
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(f"couldn't restore {backup.name} ({exc})") from exc
    make_private(Path(database))
    return previous


def _stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d-%H%M%S-%f")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m showcase.backup", description="Back up or restore your data")
    parser.add_argument("--restore", type=Path, metavar="FILE", help="replace your data with this backup")
    args = parser.parse_args(argv)
    database = database_path()
    try:
        if args.restore:
            previous = restore(database, args.restore)
            print(f"Restored {args.restore.name}." + (f" What was there before is in {previous}" if previous else ""))
            return 0
        if not Path(database).is_file():
            raise BackupError(f"there's nothing to back up yet at {database}")
        print(f"Saved {create(database, 'manual', _stamp())}\n\nAll backups, oldest first:")
        for path in list_backups(database):
            print(f"  {path}")
    except BackupError as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
