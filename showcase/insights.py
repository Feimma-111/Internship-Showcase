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
from .postings import simplify_links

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
    if p90(days) is not None:
        out["p90_days"] = p90(days)
    return out


def p90(days: Sequence[int]) -> Optional[int]:
    """The day by which 90% of your answers had arrived (past it, more waiting
    rarely changes anything). Needs 5 or more answers to mean something."""
    if len(days) < 5:
        return None
    ordered = sorted(days)
    return ordered[min(len(ordered) - 1, max(0, round(0.9 * len(ordered)) - 1))]


# ------------------------------------------------------------------ what to do about a ghost

FOLLOW_UP_WAIT = 10   # days to give a follow-up before letting go
LONG_SILENCE = 60     # past this much silence, stop chasing

ACTIONS = {           # in the order the page lists them: the time-sensitive ones first
    "follow_up": "Follow up once",
    "wait": "Give it a little longer",
    "reapply": "Let it go, reapply next season",
    "let_go": "Let it go",
}

_SINCE = {"oa": "their online assessment", "screen": "your recruiter screen", "interview": "your interview",
          "final": "your final round"}
_REACHED = {"screen": "a recruiter screen", "interview": "an interview", "final": "the final round",
            "offer": "an offer", "accepted": "an offer"}
_TALKING = ("screen", "interview", "final", "offer")   # stages where a person at the company knows you


def company_key(name: str) -> str:
    """'Globex, Inc.' and 'globex' are the same company."""
    key = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    key = re.sub(r"\b(inc|llc|ltd|corp|corporation|co|company|plc)\b", " ", key)
    return " ".join(key.split())


def _day(d: date) -> str:
    return f"{d:%B} {d.day}"


def _note(app: Dict[str, Any], me: str, via: Optional[Dict[str, Any]] = None) -> str:
    """A short follow-up message to copy. Brackets mark what you fill in."""
    company, role = app["company"], app["role"]
    applied = _d(app.get("applied_on"))
    on = f" on {_day(applied)}" if applied else ""
    if via:
        body = (f"Thanks again for your help with the {via['role']} process. I also applied for the {role} "
                f"position{on} and haven't heard back yet. Could you check where it stands, or point me to the "
                f"right person?")
    elif app["status"] == "oa":
        body = (f"I'm following up on the {role} position after the online assessment. I'm still very interested "
                f"in joining {company}. Is there any update on next steps?")
    elif app["status"] != "applied":
        stage = {"screen": "speaking with you", "interview": "my interview", "final": "the final round"}[app["status"]]
        body = (f"I'm following up on the {role} position. I enjoyed {stage} and I'm still very interested in "
                f"joining {company}. Is there any update on the timeline?")
    else:
        body = (f"I applied for the {role} position{on} and wanted to say I'm still very interested in joining "
                f"{company}. Is there anything else I can share to help with my application?")
    return f"Hi [name],\n\n{body}\n\nThank you,\n{me or '[Your name]'}"


# Who's most useful to ask, first to last.
_CONTACT_ORDER = ["referral", "recruiter", "coffee_chat", "interviewer", "event", "other"]
_THEM = {"referral": "the person who referred you", "recruiter": "the recruiter",
         "coffee_chat": "the person you had a coffee chat with", "interviewer": "your interviewer",
         "event": "the person you met", "other": "your contact"}


def best_contact(contacts: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The most useful person to ask: a referrer before a recruiter before a
    coffee chat, and the most recent of each."""
    def order(c: Dict[str, Any]) -> Any:
        kind = _CONTACT_ORDER.index(c["kind"]) if c["kind"] in _CONTACT_ORDER else len(_CONTACT_ORDER)
        return kind, -(_d(c.get("on_date")) or date.min).toordinal()
    return min(contacts, key=order)


def _them(contact: Dict[str, Any]) -> str:
    return contact["name"] or _THEM.get(contact["kind"], "your contact")


def contact_line(contact: Dict[str, Any], company: str) -> str:
    """'You had a coffee chat with Sam Lee at Zillow on November 3.'"""
    name, kind = contact["name"], contact["kind"]
    on = _d(contact.get("on_date"))
    when = f" on {_day(on)}" if on else ""
    if kind == "coffee_chat":
        return f"You had a coffee chat with {name or 'someone'} at {company}{when}."
    if kind == "recruiter":
        return f"You've talked with {name + ', a recruiter' if name else 'a recruiter'} at {company}{when}."
    if kind == "referral":
        return f"{name or 'Someone'} at {company} referred you{when}."
    if kind == "interviewer":
        return f"You've met {name or 'an interviewer'} at {company}{when}."
    if kind == "event":
        return f"You met {name or 'someone'} from {company} at an event{when}."
    return f"You've talked with {name or 'someone'} at {company}{when}."


def _contact_note(app: Dict[str, Any], contact: Dict[str, Any], me: str) -> str:
    """A message to the person you know there, asking them to check on it."""
    role = app["role"]
    applied = _d(app.get("applied_on"))
    on = f" on {_day(applied)}" if applied else ""
    met = _d(contact.get("on_date"))
    when = f" on {_day(met)}" if met else ""
    kind = contact["kind"]
    if kind == "referral":
        body = (f"Thanks again for referring me for the {role} position. I applied{on} and haven't heard back yet. "
                f"Would you be able to check where it stands?")
    else:
        opening = {"coffee_chat": f"Thanks again for taking the time to chat{when}.",
                   "event": f"It was great meeting you{when}."}.get(kind, f"Thanks again for taking the time to talk with me{when}.")
        ask = "point me to the right person" if kind == "recruiter" else "refer me if that's possible"
        body = (f"{opening} I applied for the {role} position{on} and haven't heard back yet. Would you be able "
                f"to check where it stands, or {ask}?")
    hello = contact["name"].split()[0] if contact["name"].strip() else "[name]"
    return f"Hi {hello},\n\n{body}\n\nThank you,\n{me or '[Your name]'}"


def ghost_advice(app: Dict[str, Any], state: Dict[str, Any], apps: Sequence[Dict[str, Any]], today: date,
                 answer_days: Sequence[int], me: str = "",
                 contacts: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """What to do about one ghosted or stalled application: follow up, wait,
    or let it go. Fixed rules over your own data; every date and count is
    worked out here, so the advice is the same each time you look."""
    days, mid = state["days_silent"], state["mid_process"]
    company = app["company"]
    last = _d(state["last_activity"])
    followed = _d(app.get("followed_up_on"))
    if followed and followed < last:
        followed = None   # a nudge from before the latest news doesn't count

    key = company_key(company)
    others = [a for a in apps if a["id"] != app["id"] and company_key(a["company"]) == key]
    talking = [a for a in others if a["status"] in _TALKING]
    answered = [a for a in others if heard_back(a)]
    far = [a for a in [app, *others] if rank(furthest(a)) >= STAGE_RANK["screen"]]
    known = [c for c in contacts if company_key(c["company"]) == key]
    person = best_contact(known) if known else None

    why = [f"No news for {days} days since {_SINCE[app['status']]}." if mid
           else f"No reply in the {days} days since you applied."]
    late = p90(answer_days)

    def done(action: str, steps: List[str], *, until: Optional[date] = None, note: Optional[str] = None):
        return {"action": action, "label": ACTIONS[action], "why": why, "steps": steps,
                "wait_until": until.isoformat() if until else None, "note": note}

    def let_go(reason: str) -> Dict[str, Any]:
        why.append(reason)
        if not mid and late is not None and days > late:
            why.append(f"9 in 10 of the answers you've received came within {late} days.")
        if far:
            best = max(far, key=lambda a: rank(furthest(a)))
            where = "here" if best is app else f"with them for {best['role']}"
            why.append(f"You reached {_REACHED[furthest(best)]} {where}, so they've seen you as a real candidate.")
            return done("reapply", [
                "Mark it ghosted.",
                "Send your recruiter a short thank-you and ask to be kept in mind for next season. "
                "It keeps the door open.",
                f"When {company} posts next season's internships, apply early, with a referral if you can get one.",
            ])
        if person:
            why.append(contact_line(person, company))
            return done("reapply", [
                "Mark it ghosted.",
                f"Stay in touch with {_them(person)}, and ask them about a referral when {company} posts next "
                f"season's internships.",
            ])
        return done("let_go", [
            "Mark it ghosted so it stops counting as open, and put the time into new applications.",
            f"If you know someone at {company}, ask about a referral for a future opening instead of chasing this one.",
        ])

    follow_by = today + timedelta(days=FOLLOW_UP_WAIT)
    after_note = f"Press “I followed up” once it's sent. If nothing comes back by {_day(follow_by)}, let it go."

    # 1. You've already nudged them.
    if followed:
        waited = (today - followed).days
        if waited < FOLLOW_UP_WAIT:
            until = followed + timedelta(days=FOLLOW_UP_WAIT)
            why.append(f"You followed up on {_day(followed)}.")
            return done("wait", [f"Give them until {_day(until)} to answer.", "If nothing comes back, let it go."],
                        until=until)
        return let_go(f"You followed up on {_day(followed)} and heard nothing in the {waited} days since.")

    # 2. Too long to chase.
    if days >= LONG_SILENCE:
        return let_go("A reply this late is unlikely, and a nudge now rarely changes the outcome.")

    # 3. Someone at the company already knows you from another application.
    if talking:
        other = max(talking, key=lambda a: rank(a["status"]))
        why.append(f"You have an offer from {company} for {other['role']}." if other["status"] == "offer"
                   else f"You're at the {LABELS[other['status']].lower()} stage with {company} for {other['role']}.")
        return done("follow_up", [
            "Ask that recruiter about this application. They can check on it from the inside.",
            after_note,
        ], note=_note(app, me, via=other))

    # 4. Mid-process: they've spent time on you, so a check-in is normal.
    if mid:
        why.append("Asking where things stand after an assessment is normal and costs you nothing."
                   if app["status"] == "oa" else
                   "They've already spent time talking to you, so a short check-in is normal at this point.")
        steps = [
            "Reply to the email that sent the assessment (or a recruiter there): say you're still interested and "
            "ask about next steps." if app["status"] == "oa" else
            "Email your recruiter or interviewer: thank them, say you're still interested, and ask about the timeline.",
            after_note,
        ]
        if person:
            steps.insert(1, f"You could also ask {_them(person)} to put in a word.")
        return done("follow_up", steps, note=_note(app, me))

    # 5. You know someone there: they can check on it or refer you.
    if person:
        why.append(contact_line(person, company))
        if person["note"]:
            note = " ".join(person["note"].split())
            why.append(f"Your note: “{note if len(note) <= 80 else note[:77].rstrip() + '…'}”")
        ask = ("say you haven't heard back and ask if they can check where it stands." if person["kind"] == "referral"
               else f"say you applied for {app['role']} and ask if they can check on it or refer you.")
        return done("follow_up", [f"Message {_them(person)}: {ask}", after_note],
                    note=_contact_note(app, person, me))

    # 6. Your own history says answers still arrive this late.
    if late is not None and days < late:
        later = sum(d > days for d in answer_days)
        until = _d(app["applied_on"]) + timedelta(days=late)
        why.append(f"{later} of the {len(answer_days)} answers you've received took longer than {days} days.")
        return done("wait", [f"Nothing to do yet. Waiting until {_day(until)} costs you nothing.",
                             "If it's still silent then, let it go."], until=until)

    # 7. They've answered you before, so there's a real inbox to nudge.
    if answered:
        why.append(f"{company} has answered you before, about {answered[0]['role']}.")
        return done("follow_up", [
            "Send one short note to a recruiter there (LinkedIn works) saying you're still interested.",
            after_note,
        ], note=_note(app, me))

    return let_go(f"You haven't recorded talking to anyone at {company}, so there's no one to follow up with.")


def ghost_report(apps: Sequence[Dict[str, Any]], today: date, ghost_days: int = DEFAULT_GHOST_DAYS,
                 stall_days: int = DEFAULT_STALL_DAYS, me: str = "",
                 contacts: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    answer_days = [d for d in (response_days(a) for a in apps) if d is not None]
    order = list(ACTIONS)
    ghosted, stalled, quiet = [], [], []
    for app in apps:
        state = ghost_state(app, today, ghost_days, stall_days)
        if not state:
            continue
        row = {**summary_row(app), **state}
        if state["kind"] != "quiet":
            row["advice"] = ghost_advice(app, state, apps, today, answer_days, me, contacts)
        {"ghosted": ghosted, "stalled": stalled, "quiet": quiet}[state["kind"]].append(row)
    for group in (ghosted, stalled):
        group.sort(key=lambda r: (order.index(r["advice"]["action"]), -r["days_silent"]))
    quiet.sort(key=lambda r: -r["days_silent"])
    todo = {action: sum(r["advice"]["action"] == action for r in ghosted + stalled) for action in ACTIONS}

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
        "todo": todo,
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
        "links": simplify_links(app.get("url") or ""),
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
