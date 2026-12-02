"""Application statuses and how they relate.

An application moves through *stages* (applied -> OA -> screen -> interview ->
final round -> offer -> accepted) and may end in a *closed* status (rejected,
withdrawn, ghosted). The furthest stage it ever reached is what the showcase
celebrates: an interview that ended in a rejection is still an interview.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Optional

# Stage order. Higher means further along. "saved" means not applied yet.
STAGES = ["saved", "applied", "oa", "screen", "interview", "final", "offer", "accepted"]
STAGE_RANK = {name: rank for rank, name in enumerate(STAGES)}
CLOSED = ["rejected", "withdrawn", "ghosted"]
STATUSES = STAGES + CLOSED

LABELS = {
    "saved": "Saved",
    "applied": "Applied",
    "oa": "Online assessment",
    "screen": "Recruiter screen",
    "interview": "Interview",
    "final": "Final round",
    "offer": "Offer",
    "accepted": "Accepted",
    "rejected": "Rejected",
    "withdrawn": "Withdrawn",
    "ghosted": "Ghosted",
}

# The first stage that means the company moved you forward.
FORWARD_RANK = STAGE_RANK["oa"]
# Still waiting on the company (candidates for ghost detection).
OPEN_STAGES = ["applied", "oa", "screen", "interview", "final"]


# People you've talked to at a company, outside any one application.
CONTACT_KINDS = {
    "coffee_chat": "Coffee chat",
    "recruiter": "Recruiter",
    "referral": "Referral",
    "interviewer": "Interviewer",
    "event": "Career fair or event",
    "other": "Other",
}


def is_stage(status: str) -> bool:
    return status in STAGE_RANK


def rank(status: str) -> int:
    """Stage rank; closed statuses have no rank of their own (-1)."""
    return STAGE_RANK.get(status, -1)


# Words in another tracker's status column (Simplify, a spreadsheet...) and the
# status they mean. Checked in order: the first rule whose pattern matches wins,
# so the more specific phrases come first.
_STATUS_RULES = [
    (r"accept", "accepted"),
    (r"offer", "offer"),
    (r"reject|not (been )?selected|no longer|unsuccessful|declined by|turned down", "rejected"),
    (r"ghost|no response", "ghosted"),
    (r"withdr|declined|retracted", "withdrawn"),
    (r"final|onsite|on-site|superday|super day", "final"),
    (r"interview|technical|behavioral|round", "interview"),
    (r"\boa\b|assessment|coding (challenge|test)|hackerrank|codesignal|take[- ]?home|challenge", "oa"),
    (r"screen|phone|recruiter|hr call|chat", "screen"),
    (r"saved|bookmark|wish|interested|to apply|not applied|draft", "saved"),
    (r"appl|submit|review|pending|in progress|waiting", "applied"),
]


def normalize_status(text: Optional[str]) -> Optional[str]:
    """Map a free-text status ("Interviewing", "Online Assessment") to ours."""
    if text is None:
        return None
    value = text.strip().lower()
    if not value:
        return None
    if value in STATUSES:
        return value
    for pattern, status in _STATUS_RULES:
        if re.search(pattern, value):
            return status
    return None


_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def parse_date(text: Optional[str]) -> Optional[date]:
    """Dates as trackers export them: 2026-09-14, 9/14/2026, 14 Sep 2026,
    Sep 14, 2026, 2026-09-14T17:03:00Z. Returns None when unreadable."""
    if not text:
        return None
    value = str(text).strip()
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", value)
    if m:
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", value)
    if m:  # US order: month/day/year
        year = int(m[3])
        year += 2000 if year < 100 else 0
        return _safe_date(year, int(m[1]), int(m[2]))
    m = re.match(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})", value)
    if m and m[2].lower() in _MONTHS:
        return _safe_date(int(m[3]), _MONTHS[m[2].lower()], int(m[1]))
    m = re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", value)
    if m and m[1].lower() in _MONTHS:
        return _safe_date(int(m[3]), _MONTHS[m[1].lower()], int(m[2]))
    return None


def _safe_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_month(text: Optional[str]) -> Optional[str]:
    """A graduation-style month ("May 2027", "2027-05", "05/2027", "Spring
    2027") as 'YYYY-MM'. A bare year counts as May of that year."""
    if not text:
        return None
    value = str(text).strip().lower()
    m = re.search(r"(\d{4})-(\d{1,2})", value)
    if m and 1 <= int(m[2]) <= 12:
        return f"{int(m[1]):04d}-{int(m[2]):02d}"
    m = re.search(r"\b(\d{1,2})/(\d{4})\b", value)
    if m and 1 <= int(m[1]) <= 12:
        return f"{int(m[2]):04d}-{int(m[1]):02d}"
    m = re.search(r"\b([a-z]{3})[a-z]*\.?\s*'?(\d{4}|\d{2})\b", value)
    if m and m[1] in _MONTHS:
        year = int(m[2]) + (2000 if len(m[2]) == 2 else 0)
        return f"{year:04d}-{_MONTHS[m[1]]:02d}"
    seasons = {"spring": 5, "summer": 8, "fall": 12, "autumn": 12, "winter": 12}
    m = re.search(r"\b(spring|summer|fall|autumn|winter)\s+(\d{4})\b", value)
    if m:
        return f"{int(m[2]):04d}-{seasons[m[1]]:02d}"
    m = re.search(r"\b(20\d{2})\b", value)
    if m:
        return f"{int(m[1]):04d}-05"
    return None


def month_label(month: Optional[str]) -> str:
    if not month:
        return "unknown"
    year, mon = month.split("-")
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{names[int(mon) - 1]} {year}"
