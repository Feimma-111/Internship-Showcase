"""Watching for new internship listings and sending them to your phone.

Runs on its own, every few hours, on any computer that stays on (a Raspberry
Pi is plenty). It needs only Python 3.9+ and no packages:

    python3 -m showcase.watch              check now, and notify about new matches
    python3 -m showcase.watch --dry-run    print what matches; send and save nothing
    python3 -m showcase.watch --test       send a test notification

Listings come from Simplify's public internship list on GitHub. Your filters
are in watch.json (its place is printed by every command), created with
defaults the first time. Notifications go through ntfy (https://ntfy.sh):
install its app and subscribe to the topic in watch.json. Anyone who knows a
topic can read it, so the topic is a long random name. Only public listings
are ever sent.

On the computer that has the app's database, listings you've already applied to
are left out. Elsewhere there's no database to read, so they aren't.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Set, Tuple

from .insights import company_key
from .paths import database_path, default_data_dir

FEED = "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json"
MAX_FEED = 80_000_000
PER_MESSAGE = 10          # listings in one notification
MAX_MESSAGE = 3_800       # bytes; ntfy turns anything over 4096 into an attachment
FIRST_RUN = 10            # the first check sends only the newest few, not everything already open
FAILURES_BEFORE_ALERT = 8  # about a day of failed checks

DEFAULTS: Dict[str, Any] = {
    "feed": FEED,
    "terms": ["Summer 2027"],
    "include_unlisted_terms": False,     # listings that don't say which season they're for
    "roles": ["software", "swe", "sde", "developer", "full stack", "backend", "back end", "frontend", "front end",
              "mobile", "ios", "android", "machine learning", "ml", "ai", "data science", "data scientist"],
    "skip": ["phd", "ph.d", "master's", "masters", "mba", "new grad", "senior", "staff"],
    "degree": "Bachelor's",              # "" for any
    "us_only": True,
    "favorite_places": [],               # listed first and marked, e.g. ["Seattle", "WA", "Remote"]
    "ntfy_server": "https://ntfy.sh",
    "ntfy_topic": "",
}


class WatchError(Exception):
    """The check couldn't finish; the message says why, in words."""


# ------------------------------------------------------------------ files

def load_config(path: Path) -> Dict[str, Any]:
    """The saved filters over the defaults. Creates the file the first time."""
    saved: Dict[str, Any] = {}
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise WatchError(f"{path} isn't valid JSON ({exc})") from exc
        if not isinstance(saved, dict):
            raise WatchError(f"{path} should hold one JSON object")
    unknown = sorted(set(saved) - set(DEFAULTS))
    if unknown:
        raise WatchError(f"{path} has settings that don't exist: {', '.join(unknown)}")
    config = {**DEFAULTS, **saved}
    if not config["ntfy_topic"]:
        config["ntfy_topic"] = "internships-" + secrets.token_hex(12)
    if config != saved:
        _write(path, config, indent=2)
    return config


def load_state(path: Path) -> Dict[str, Any]:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except FileNotFoundError:
        return {}
    except ValueError:
        return {}      # damaged: treated as a first run, which sends only a few


def _write(path: Path, data: Any, indent: Optional[int] = None) -> None:
    """Replace the file in one step, so losing power can't leave half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".new")
    with open(temporary, "w", encoding="utf-8") as out:
        json.dump(data, out, indent=indent, ensure_ascii=False)
        out.flush()
        os.fsync(out.fileno())
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


# ------------------------------------------------------------------ what you've applied to

class Applied(NamedTuple):
    ids: Set[str]                       # Simplify's id for the job
    names: Set[Tuple[str, str]]         # (company, title), for ones added another way


def load_applied(database: Path) -> Applied:
    """Your applications, from the app's database (only read, never changed)."""
    applied = Applied(set(), set())
    if not database.exists():
        return applied
    try:
        db = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
        try:
            rows = db.execute("SELECT company, role, url FROM applications WHERE status <> 'saved'").fetchall()
        finally:
            db.close()
    except sqlite3.Error as exc:
        raise WatchError(f"couldn't read your applications ({exc})") from exc
    for company, role, url in rows:
        found = re.search(r"simplify\.jobs/(?:jobs/click|p)/([0-9a-f-]{36})", url or "")
        if found:
            applied.ids.add(found.group(1))
        applied.names.add((company_key(company), _words(role).strip()))
    return applied


def already_applied(row: Dict[str, Any], applied: Applied) -> bool:
    return row["id"] in applied.ids or (company_key(str(row["company_name"])),
                                        _words(str(row["title"])).strip()) in applied.names


# ------------------------------------------------------------------ the list

def fetch_feed(url: str, etag: str = "") -> Tuple[Optional[List[Dict[str, Any]]], str]:
    """(listings, etag); listings is None when nothing changed since ``etag``."""
    headers = {"User-Agent": "InternshipShowcase/1.0"}
    if etag:
        headers["If-None-Match"] = etag
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=90) as response:
            body = response.read(MAX_FEED + 1)
            new_etag = response.headers.get("ETag") or ""
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 304:
            return None, etag
        raise WatchError(f"the listings site answered with error {exc.code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise WatchError(f"couldn't reach the listings site ({exc})") from exc
    if len(body) > MAX_FEED:
        raise WatchError("the listings file is far larger than expected")
    try:
        rows = json.loads(body)
    except ValueError as exc:
        raise WatchError("the listings file wasn't readable") from exc
    if not isinstance(rows, list):
        raise WatchError("the listings file has changed shape")
    good = [r for r in rows if isinstance(r, dict) and r.get("id") and r.get("title") and r.get("company_name")]
    if rows and not good:
        raise WatchError("the listings file has changed shape")
    return good, new_etag


def is_open(row: Dict[str, Any]) -> bool:
    return bool(row.get("active")) and row.get("is_visible", True) is not False


# ------------------------------------------------------------------ filters

_STATES = ("AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|"
           "OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|PR")
_US = re.compile(rf",\s*(?:{_STATES})$|^(?:NYC|SF|LA|Remote)$|\bUSA?\b|United States")


def _words(text: str) -> str:
    return re.sub(r"[\s\-_/]+", " ", text).casefold()


def has_any(text: str, phrases: List[str]) -> bool:
    """Whole words only, so "ai" doesn't match "retail"."""
    text = _words(text)
    return any(re.search(rf"(?<!\w){re.escape(_words(p).strip())}(?!\w)", text) for p in phrases if p.strip())


def matches(row: Dict[str, Any], config: Dict[str, Any]) -> bool:
    title = str(row["title"])
    if not has_any(title, config["roles"]) or has_any(title, config["skip"]):
        return False
    terms = [t for t in row.get("terms") or [] if t and t != "N/A"]
    if config["terms"]:
        if terms and not set(terms) & set(config["terms"]):
            return False
        if not terms and not config["include_unlisted_terms"] and not has_any(title, config["terms"]):
            return False
    degrees = row.get("degrees") or []
    if config["degree"] and degrees and config["degree"] not in degrees:
        return False
    places = row.get("locations") or []
    return not (config["us_only"] and places and not any(_US.search(p) for p in places))


def is_favorite(row: Dict[str, Any], config: Dict[str, Any]) -> bool:
    return any(has_any(place, config["favorite_places"]) for place in row.get("locations") or [])


def pick(rows: List[Dict[str, Any]], config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The matches, one per company and title, favorite places first, then newest."""
    found: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for row in rows:
        if not matches(row, config):
            continue
        key = (_words(str(row["company_name"])), _words(str(row["title"])))
        if key in found:      # the same job listed once per office
            places = found[key]["locations"]
            places.extend(p for p in row.get("locations") or [] if p not in places)
        else:
            found[key] = {**row, "locations": list(row.get("locations") or [])}
    return sorted(found.values(), key=lambda r: (not is_favorite(r, config), -(r.get("date_posted") or 0)))


# ------------------------------------------------------------------ notifications

def link(row: Dict[str, Any]) -> str:
    if row.get("source") == "Simplify":
        return f"https://simplify.jobs/p/{row['id']}"
    return str(row.get("url") or "")


def describe(row: Dict[str, Any], config: Dict[str, Any]) -> str:
    places = sorted(row["locations"], key=lambda p: not has_any(p, config["favorite_places"]))
    where = ", ".join(places[:2]) + (f" +{len(places) - 2}" if len(places) > 2 else "")
    star = "★ " if is_favorite(row, config) else ""
    title = str(row["title"])
    title = title if len(title) <= 110 else title[:109] + "…"
    return f"{star}{row['company_name']}: {title}" + (f" ({where})" if where else "") + f"\n{link(row)}"


def messages(rows: List[Dict[str, Any]], config: Dict[str, Any]) -> List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]:
    """Notifications of up to ten listings each, with the listings in them; nothing is left out."""
    groups: List[List[Dict[str, Any]]] = []
    size = 0
    for row in rows:
        length = len(describe(row, config).encode()) + 2
        if not groups or len(groups[-1]) >= PER_MESSAGE or size + length > MAX_MESSAGE:
            groups.append([])
            size = 0
        groups[-1].append(row)
        size += length
    out = []
    for i, group in enumerate(groups):
        title = f"{len(rows)} new internship{'s' if len(rows) != 1 else ''}"
        if len(groups) > 1:
            title += f" ({i + 1} of {len(groups)})"
        message = {"title": title, "message": "\n\n".join(describe(r, config) for r in group),
                   # Favorite places buzz; the rest arrive quietly.
                   "priority": 4 if any(is_favorite(r, config) for r in group) else 2}
        if len(group) == 1 and link(group[0]):
            message["click"] = link(group[0])
        out.append((message, group))
    return out


def send(message: Dict[str, Any], config: Dict[str, Any]) -> None:
    body = json.dumps({"topic": config["ntfy_topic"], **message}).encode()
    request = urllib.request.Request(config["ntfy_server"].rstrip("/") + "/", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "InternshipShowcase/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        exc.close()
        raise WatchError(f"the notification service answered with error {exc.code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise WatchError(f"couldn't reach the notification service ({exc})") from exc


# ------------------------------------------------------------------ one check

def check(config: Dict[str, Any], state_path: Path, database: Path) -> str:
    """Look for listings that weren't open last time, and send the matches."""
    state = load_state(state_path)
    first = "seen" not in state
    try:
        rows, etag = fetch_feed(config["feed"], "" if first else state.get("etag", ""))
        if rows is None:
            if state.get("failures"):
                _write(state_path, {**state, "failures": 0})
            return "no change to the list"
        if not rows and state.get("seen"):
            raise WatchError("the listings file came back empty")   # don't forget what's been seen
        # Every open listing counts as seen, matching or not, so changing the
        # filters later doesn't send months of old ones.
        seen = set(state.get("seen", []))
        open_rows = [r for r in rows if is_open(r)]
        applied = load_applied(database)
        found = pick([r for r in open_rows if r["id"] not in seen and not already_applied(r, applied)], config)
        total = len(found)
        if first:
            found = sorted(found, key=lambda r: -(r.get("date_posted") or 0))[:FIRST_RUN]
        # Each notification is recorded as it's sent, so if a later one fails
        # the next check sends only what's missing.
        for message, group in messages(found, config):
            send(message, config)
            if not first:
                keys = {(_words(str(r["company_name"])), _words(str(r["title"]))) for r in group}
                seen |= {r["id"] for r in open_rows
                         if (_words(str(r["company_name"])), _words(str(r["title"]))) in keys}
                _write(state_path, {**state, "seen": sorted(seen)})
    except WatchError as exc:
        state = load_state(state_path)
        failures = int(state.get("failures", 0)) + 1
        _write(state_path, {**state, "failures": failures})
        if failures == FAILURES_BEFORE_ALERT:
            try:
                send({"title": "Internship watcher needs a look", "priority": 3,
                      "message": f"The last {failures} checks failed: {exc}."}, config)
            except WatchError:
                pass
        raise
    # Listings that dropped off the file are forgotten; closed ones are kept in
    # case they flicker back open.
    listed = {r["id"] for r in rows}
    seen = (seen & listed) | {r["id"] for r in open_rows}
    _write(state_path, {"seen": sorted(seen), "etag": etag, "failures": 0, "checked_at": int(time.time())})
    if first:
        return f"first check: {total} open listings match; sent the newest {len(found)}. From now on, only new ones"
    return f"{total} new match{'es' if total != 1 else ''} sent" if total else "nothing new that matches"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m showcase.watch", description="Watch for new internship listings")
    parser.add_argument("--dry-run", action="store_true", help="print what matches; send and save nothing")
    parser.add_argument("--test", action="store_true", help="send a test notification")
    parser.add_argument("--config", type=Path, default=default_data_dir() / "watch.json")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        print(f"{time.strftime('%Y-%m-%d %H:%M')}  filters: {args.config}")
        if args.test:
            send({"title": "Internship watcher", "message": "It works. New listings will show up here."}, config)
            print(f"sent a test to the topic {config['ntfy_topic']}")
        elif args.dry_run:
            rows, _ = fetch_feed(config["feed"])
            applied = load_applied(Path(database_path()))
            matching = [r for r in rows or [] if is_open(r) and matches(r, config)]
            found = pick([r for r in matching if not already_applied(r, applied)], config)
            print(f"left out {sum(already_applied(r, applied) for r in matching)} you've already applied to")
            week = [r for r in found if (r.get("date_posted") or 0) > time.time() - 7 * 86400]
            print(f"{len(found)} open listings match, {len(week)} from the last 7 days:\n")
            print("\n\n".join(describe(r, config) for r in week))
        else:
            print(check(config, args.config.with_name("watch-state.json"), Path(database_path())))
    except WatchError as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
