"""Importing applications from a CSV: Simplify's "Export CSV", or any
spreadsheet with a company and a role column.

1. ``preview`` reads the file, guesses which column is which (you can change
   the guesses in the app), and shows how the statuses will be read.
2. ``commit`` adds new applications and updates ones you've imported before,
   matched by company + role. Re-importing a newer export is safe: a status
   only ever moves forward (Applied -> Interview), or closes (-> Rejected);
   it's never moved backwards by an older file, and nothing is duplicated.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import CLOSED, LABELS, is_stage, normalize_status, parse_date, rank
from .postings import is_link
from .store import Store

FIELDS = ["company", "role", "status", "applied_on", "updated_on", "location", "url", "notes"]
FIELD_LABELS = {
    "company": "Company", "role": "Role / title", "status": "Status", "applied_on": "Date applied",
    "updated_on": "Status date", "location": "Location", "url": "Link", "notes": "Notes",
}

# Header words for each field, most specific first. A header is given to the
# first field whose pattern matches it.
_GUESS = [
    ("updated_on", r"updated|last (modified|update|activity|change)|status (date|changed)|modified|date (of )?status"),
    ("applied_on", r"date applied|applied( on| date| at)?$|application date|date submitted|submitted|^date$|created"),
    ("company", r"company|employer|organi[sz]ation|^org$|firm"),
    ("role", r"position|job title|^title$|role|job name|^job$|opening"),
    ("status", r"status|stage|state|outcome"),
    ("location", r"location|city|office|where"),
    ("url", r"url|link|posting|job page|website"),
    ("notes", r"note|comment|description"),
]

MAX_ROWS = 5000


def read_csv(text: str) -> List[List[str]]:
    text = text.lstrip("﻿")
    if not text.strip():
        raise ValueError("the file is empty")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [row for row in csv.reader(io.StringIO(text), dialect) if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise ValueError("the file needs a header row and at least one application")
    if len(rows) > MAX_ROWS + 1:
        raise ValueError(f"that's more than {MAX_ROWS} rows; split the file")
    return rows


def guess_mapping(headers: List[str]) -> Dict[str, Optional[int]]:
    mapping: Dict[str, Optional[int]] = {f: None for f in FIELDS}
    taken = set()
    for field, pattern in _GUESS:
        for i, header in enumerate(headers):
            if i in taken:
                continue
            if re.search(pattern, header.strip().lower()):
                mapping[field] = i
                taken.add(i)
                break
    return mapping


def _cell(row: List[str], index: Optional[int]) -> str:
    if index is None or index >= len(row):
        return ""
    return row[index].strip()


def records(rows: List[List[str]], mapping: Dict[str, Optional[int]]) -> List[Dict[str, Any]]:
    """Each data row as an application, with any problem noted."""
    out = []
    for line, row in enumerate(rows[1:], start=2):
        raw_status = _cell(row, mapping.get("status"))
        status = normalize_status(raw_status) if raw_status else "applied"
        applied = parse_date(_cell(row, mapping.get("applied_on")))
        updated = parse_date(_cell(row, mapping.get("updated_on")))
        rec = {
            "line": line,
            "company": _cell(row, mapping.get("company")),
            "role": _cell(row, mapping.get("role")),
            "status": status or "applied",
            "raw_status": raw_status,
            "status_understood": status is not None,
            "applied_on": applied.isoformat() if applied else None,
            "updated_on": updated.isoformat() if updated else None,
            "location": _cell(row, mapping.get("location")),
            "url": _link(_cell(row, mapping.get("url"))),
            "notes": _cell(row, mapping.get("notes")),
        }
        rec["problem"] = (
            "no company" if not rec["company"] else "no role" if not rec["role"] else None
        )
        out.append(rec)
    return out


def preview(text: str, mapping: Optional[Dict[str, Optional[int]]] = None) -> Dict[str, Any]:
    rows = read_csv(text)
    headers = [h.strip() for h in rows[0]]
    mapping = mapping or guess_mapping(headers)
    recs = records(rows, mapping)
    statuses: Dict[str, Dict[str, Any]] = {}
    for r in recs:
        if r["raw_status"]:
            entry = statuses.setdefault(r["raw_status"], {"raw": r["raw_status"], "status": r["status"],
                                                          "label": LABELS[r["status"]], "understood": r["status_understood"],
                                                          "count": 0})
            entry["count"] += 1
    return {
        "headers": headers,
        "mapping": mapping,
        "fields": [{"key": f, "label": FIELD_LABELS[f]} for f in FIELDS],
        "rows": len(recs),
        "sample": recs[:8],
        "statuses": sorted(statuses.values(), key=lambda s: -s["count"]),
        "problems": sum(1 for r in recs if r["problem"]),
        "missing_dates": sum(1 for r in recs if not r["applied_on"] and r["status"] != "saved"),
    }


def commit(store: Store, text: str, mapping: Dict[str, Optional[int]], today: Optional[date] = None) -> Dict[str, Any]:
    today = today or date.today()
    rows = read_csv(text)
    added = updated = unchanged = 0
    skipped: List[str] = []
    changes: List[str] = []
    for rec in records(rows, mapping):
        if rec["problem"]:
            skipped.append(f"Line {rec['line']}: {rec['problem']}")
            continue
        status = rec["status"]
        existing = store.find_application(rec["company"], rec["role"])
        if existing and rec["applied_on"] and existing.get("applied_on"):
            gap = abs((date.fromisoformat(rec["applied_on"]) - date.fromisoformat(existing["applied_on"])).days)
            if gap > 120:
                existing = None  # same role, a later recruiting season: a new application
        if not existing:
            store.add_application(
                {**rec, "source": "import", "applied_on": rec["applied_on"] or (None if status == "saved" else today.isoformat())},
                status_date=rec["updated_on"], estimated=True,
            )
            added += 1
            continue

        changed = False
        details = {k: rec[k] for k in ("location", "url") if rec[k] and not existing.get(k)}
        if rec["url"] and not is_link(existing.get("url")):
            details["url"] = rec["url"]
        if rec["applied_on"] and not existing.get("applied_on"):
            details["applied_on"] = rec["applied_on"]
        if details:
            store.update_application(existing["id"], details)
            changed = True
        if _moves_forward(existing, status):
            store.set_status(existing["id"], status, rec["updated_on"] or today.isoformat(),
                             estimated=not rec["updated_on"], note="from import")
            changes.append(f"{existing['company']}: {LABELS[existing['status']]} → {LABELS[status]}")
            changed = True
        if changed:
            updated += 1
        else:
            unchanged += 1
    return {"added": added, "updated": updated, "unchanged": unchanged, "skipped": skipped, "changes": changes}


def _link(value: str) -> str:
    """Only real web addresses: Simplify writes "N/A" for jobs without one."""
    return value.strip() if is_link(value) else ""


# ------------------------------------------------------------------ Simplify exports in a folder

SIMPLIFY_EXPORT = re.compile(r"^simplify.*\.csv$", re.IGNORECASE)   # Simplify_Tracked_Jobs_2026-11-30.csv


def default_folder() -> Path:
    return Path.home() / "Downloads"


def newest_export(folder: Path) -> Optional[Path]:
    """The most recently saved Simplify export in ``folder``, if there is one.
    Raises PermissionError when the system hasn't let the app read the folder."""
    found = [p for p in folder.iterdir() if p.is_file() and SIMPLIFY_EXPORT.match(p.name)]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def fingerprint(path: Path) -> str:
    """Changes whenever a different or newer export is saved."""
    stat = path.stat()
    return f"{path.name}|{int(stat.st_mtime)}|{stat.st_size}"


def _moves_forward(existing: Dict[str, Any], status: str) -> bool:
    """A newer export may advance or close an application, never undo
    progress you recorded here."""
    current = existing["status"]
    if status == current:
        return False
    if current in CLOSED:
        return False
    if status in CLOSED:
        return True
    best = max([rank(current)] + [rank(e["status"]) for e in existing["events"]])
    return is_stage(status) and rank(status) > best
