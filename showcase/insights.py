"""Everything worked out from your applications: the showcase numbers, the
funnel, your wins, which applications have gone silent (ghosted), and how long
companies actually take to answer you.

Pure functions over the dicts ``Store.list_applications`` returns, so they're
easy to test with a fixed ``today``.
"""

from __future__ import annotations

import re
import statistics
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Sequence

from .models import FORWARD_RANK, LABELS, OPEN_STAGES, STAGE_RANK, rank

DEFAULT_GHOST_DAYS = 30        # no reply at all after this long -> ghosted
DEFAULT_STALL_DAYS = 21        # silence after an OA/interview this long -> ghosted mid-process


def _d(value: Optional[str]) -> Optional[date]:
    return date.fromisoformat(value[:10]) if value else None


# ------------------------------------------------------------------ one application

def furthest(app: Dict[str, Any]) -> str:
    """The furthest stage it reached, even if it has closed since."""
    best = "applied" if app.get("applied_on") else "saved"
    for event in app["events"]:
        if rank(event["status"]) > rank(best):
            best = event["status"]
    if rank(app["status"]) > rank(best):
        best = app["status"]
    return best


def reached_on(app: Dict[str, Any], stage: str) -> Optional[str]:
    for event in app["events"]:
        if event["status"] == stage:
            return event["on_date"]
    return None


def last_activity(app: Dict[str, Any]) -> Optional[str]:
    dates = [e["on_date"] for e in app["events"]]
    if app.get("applied_on"):
        dates.append(app["applied_on"])
    return max(dates) if dates else None


def heard_back(app: Dict[str, Any]) -> bool:
    """The company answered: moved you forward or rejected you."""
    return rank(furthest(app)) >= FORWARD_RANK or any(e["status"] == "rejected" for e in app["events"]) \
        or app["status"] == "rejected"


def moved_forward(app: Dict[str, Any]) -> bool:
    return rank(furthest(app)) >= FORWARD_RANK


def first_response(app: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    for event in app["events"]:
        if event["status"] != "applied" and (rank(event["status"]) >= FORWARD_RANK or event["status"] == "rejected"):
            return event
    return None


def response_days(app: Dict[str, Any]) -> Optional[int]:
    """Days from applying to the company's first answer, when both dates are
    real (imported applications whose answer date wasn't known don't count)."""
    event = first_response(app)
    applied = _d(app.get("applied_on"))
    if not event or event["estimated"] or not applied:
        return None
    days = (_d(event["on_date"]) - applied).days
    return days if days >= 0 else None


_FAMILIES = [
    ("Quant & trading", r"quant|trad(ing|er)|market making"),
    ("ML & AI", r"machine learning|\bml\b|\bai\b|artificial intelligence|deep learning|research scientist|llm|nlp|computer vision"),
    # Before "Data": a bank's "Summer Analyst" is a finance role, not a data one.
    ("Finance & business", r"invest|bank|private equity|equity research|wealth|asset management|summer analyst|m&a"),
    ("Data", r"data|analytics|analyst|business intelligence|\bbi\b"),
    ("Hardware & embedded", r"hardware|embedded|firmware|electrical|fpga|asic|silicon|chip|robotics"),
    ("Security", r"security|cyber"),
    ("Product & design", r"product|\bux\b|\bui\b|design"),
    ("Software engineering", r"software|swe|developer|engineer|full[- ]?stack|back[- ]?end|front[- ]?end|mobile|ios|android|web|devops|infrastructure|platform|cloud|sre"),
    ("Finance & business", r"financ|invest|bank|account|consult|business|operations|strategy|marketing|sales"),
]


def role_family(role: str) -> str:
    for name, pattern in _FAMILIES:
        if re.search(pattern, role, re.IGNORECASE):
            return name
    return "Other"


# ------------------------------------------------------------------ ghosts

def ghost_state(app: Dict[str, Any], today: date, ghost_days: int = DEFAULT_GHOST_DAYS,
                stall_days: int = DEFAULT_STALL_DAYS) -> Optional[Dict[str, Any]]:
    """Whether an open application has gone quiet. Returns None for ones that
    are closed, not applied yet, or snoozed ("still hopeful")."""
    if app["status"] not in OPEN_STAGES or not app.get("applied_on"):
        return None
    snooze = _d(app.get("snoozed_until"))
    if snooze and today < snooze:
        return None
    last = _d(last_activity(app))
    if not last:
        return None
    silent = (today - last).days
    mid_process = app["status"] != "applied"
    limit = stall_days if mid_process else ghost_days
    watch = max(7, limit // 2)  # halfway there: "going quiet"
    if silent >= limit:
        kind = "stalled" if mid_process else "ghosted"
    elif silent >= watch:
        kind = "quiet"
    else:
        return None
    return {"kind": kind, "days_silent": silent, "limit": limit, "last_activity": last.isoformat(),
            "mid_process": mid_process}


def response_timing(apps: Sequence[Dict[str, Any]], ghost_days: int) -> Dict[str, Any]:
    """How long companies take to answer *you*, from your own history."""
    days = sorted(d for d in (response_days(a) for a in apps) if d is not None)
    out: Dict[str, Any] = {"samples": len(days)}
    if not days:
        return out
    out["median_days"] = round(statistics.median(days))
    out["within_threshold_pct"] = round(100 * sum(d <= ghost_days for d in days) / len(days))
    if len(days) >= 5:
        # The day by which 90% of your answers had arrived: past it, more
        # waiting rarely changes anything.
        index = min(len(days) - 1, max(0, round(0.9 * len(days)) - 1))
        out["p90_days"] = days[index]
    return out


def ghost_report(apps: Sequence[Dict[str, Any]], today: date, ghost_days: int = DEFAULT_GHOST_DAYS,
                 stall_days: int = DEFAULT_STALL_DAYS) -> Dict[str, Any]:
    ghosted, stalled, quiet = [], [], []
    for app in apps:
        state = ghost_state(app, today, ghost_days, stall_days)
        if not state:
            continue
        row = {**summary_row(app), **state}
        {"ghosted": ghosted, "stalled": stalled, "quiet": quiet}[state["kind"]].append(row)
    for group in (ghosted, stalled, quiet):
        group.sort(key=lambda r: -r["days_silent"])

    # Ghost rate: of applications old enough to judge, the share that never
    # got any answer (still silent, or already marked ghosted).
    cutoff = today - timedelta(days=ghost_days)
    old_enough = [a for a in apps if a.get("applied_on") and _d(a["applied_on"]) <= cutoff
                  and a["status"] not in ("saved", "withdrawn")]
    silent = [a for a in old_enough if not heard_back(a)]
    confirmed = sum(1 for a in apps if a["status"] == "ghosted")
    return {
        "ghosted": ghosted,
        "stalled": stalled,
        "quiet": quiet,
        "ghost_days": ghost_days,
        "stall_days": stall_days,
        "judged": len(old_enough),
        "never_answered": len(silent),
        "ghost_rate_pct": round(100 * len(silent) / len(old_enough)) if old_enough else None,
        "confirmed": confirmed,
        "timing": response_timing(apps, ghost_days),
    }


# ------------------------------------------------------------------ showcase

def summary_row(app: Dict[str, Any]) -> Dict[str, Any]:
    top = furthest(app)
    return {
        "id": app["id"],
        "company": app["company"],
        "role": app["role"],
        "status": app["status"],
        "applied_on": app.get("applied_on"),
        "furthest": top,
        "furthest_label": LABELS[top],
        "reached_on": reached_on(app, top),
        "family": role_family(app["role"]),
    }


FUNNEL = [
    ("applied", "Applied"),
    ("heard", "Heard back"),
    ("forward", "Moved forward"),
    ("interview", "Interviewed"),
    ("final", "Final round"),
    ("offer", "Offer"),
]


def overview(apps: Sequence[Dict[str, Any]], today: date, ghost_days: int = DEFAULT_GHOST_DAYS,
             stall_days: int = DEFAULT_STALL_DAYS, weeks: int = 16) -> Dict[str, Any]:
    applied = [a for a in apps if a["status"] != "saved" and a.get("applied_on")]
    counts = {
        "applied": len(applied),
        "heard": sum(heard_back(a) for a in applied),
        "forward": sum(moved_forward(a) for a in applied),
        "interview": sum(rank(furthest(a)) >= STAGE_RANK["interview"] for a in applied),
        "final": sum(rank(furthest(a)) >= STAGE_RANK["final"] for a in applied),
        "offer": sum(rank(furthest(a)) >= STAGE_RANK["offer"] for a in applied),
    }
    funnel = []
    for key, label in FUNNEL:
        n = counts[key]
        funnel.append({"key": key, "label": label, "count": n,
                       "pct_of_applied": round(100 * n / counts["applied"], 1) if counts["applied"] else None})

    wins = [summary_row(a) for a in applied if moved_forward(a)]
    wins.sort(key=lambda w: (rank(w["furthest"]), w["reached_on"] or w["applied_on"] or ""), reverse=True)

    # Week by week: how each week's batch of applications turned out.
    start = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    buckets = {(start + timedelta(weeks=i)).isoformat(): {"week": (start + timedelta(weeks=i)).isoformat(),
                                                          "forward": 0, "rejected": 0, "no_answer": 0}
               for i in range(weeks)}
    for app in applied:
        day = _d(app["applied_on"])
        monday = (day - timedelta(days=day.weekday())).isoformat()
        if monday not in buckets:
            continue
        bucket = buckets[monday]
        if moved_forward(app):
            bucket["forward"] += 1
        elif heard_back(app):
            bucket["rejected"] += 1
        else:
            bucket["no_answer"] += 1

    families: Dict[str, Dict[str, Any]] = {}
    for app in applied:
        fam = families.setdefault(role_family(app["role"]), {"family": role_family(app["role"]), "applied": 0,
                                                              "forward": 0})
        fam["applied"] += 1
        fam["forward"] += moved_forward(app)
    for fam in families.values():
        fam["forward_pct"] = round(100 * fam["forward"] / fam["applied"]) if fam["applied"] else 0

    ghosts = ghost_report(apps, today, ghost_days, stall_days)
    first = min((a["applied_on"] for a in applied), default=None)
    return {
        "counts": counts,
        "companies": len({a["company"].strip().lower() for a in applied}),
        "saved": sum(1 for a in apps if a["status"] == "saved"),
        "active": sum(1 for a in applied if a["status"] in OPEN_STAGES),
        "first_applied": first,
        "funnel": funnel,
        "wins": wins,
        "weekly": list(buckets.values()),
        "families": sorted(families.values(), key=lambda f: -f["applied"]),
        "ghosts": {k: ghosts[k] for k in ("ghost_rate_pct", "judged", "never_answered", "confirmed", "timing")}
        | {"flagged": len(ghosts["ghosted"]) + len(ghosts["stalled"])},
    }


def brag_facts(data: Dict[str, Any], profile: Dict[str, Any]) -> str:
    """The showcase as a fact sheet for the AI's brag-sheet write-up."""
    c = data["counts"]
    lines = [
        f"Applications sent: {c['applied']} to {data['companies']} companies.",
        f"Companies that moved me forward (assessment, screen or interview): {c['forward']}.",
        f"Reached an interview or further: {c['interview']}. Reached a final round or further: {c['final']}. "
        f"Offers: {c['offer']}.",
    ]
    if c["applied"]:
        lines.append(f"Share of applications that moved forward: {round(100 * c['forward'] / c['applied'])}%.")
    stage_order = ["accepted", "offer", "final", "interview", "screen", "oa"]
    for stage in stage_order:
        names = [f"{w['company']} ({w['role']})" for w in data["wins"] if w["furthest"] == stage]
        if names:
            lines.append(f"{LABELS[stage]}: " + "; ".join(names[:8]) + ".")
    if profile.get("school"):
        lines.append(f"School: {profile['school']}" + (f", {profile['major']}" if profile.get("major") else "") + ".")
    for h in (profile.get("highlights") or [])[:3]:
        lines.append(f"Resume highlight: {h}")
    return "\n".join(lines)
