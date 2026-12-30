"""Ask AI: a chat with your local AI that knows your search.

The model gets a block of facts worked out here (your profile, the showcase
numbers, every open application, the ghost advice, the people you know,
recent odds checks) plus the recent conversation. A free-form answer can't
be filtered the way the other AI jobs are, so numbers it quotes that aren't
in the facts (or in what you wrote) are pointed out under the answer instead.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Set

from . import insights
from .models import CLOSED, CONTACT_KINDS, LABELS, OPEN_STAGES, month_label
from .store import Store

SYSTEM = """\
You are the assistant inside Internship Showcase, an app a student uses to \
track their internship applications. You run on their own computer, so \
nothing they tell you leaves it.

How to answer:
- For anything about their applications, resume, contacts or odds, use only \
the facts below. If the facts don't cover something, say so plainly instead \
of guessing.
- Never invent numbers, dates, companies or people. Quote numbers exactly as \
the facts give them.
- Be honest and direct. They want an objective view, not cheerleading.
- Keep answers short: a few sentences or a short list, unless they ask for more.
- You can also give general advice about internships, resumes, interviews \
and networking, and help write messages and emails.
- "Advice" lines below come from the app's own rules. Explain or build on \
them; if you disagree, say why.

Facts as of {today}:

{facts}"""

MAX_OPEN = 80        # open applications listed one by one
MAX_CLOSED = 30      # closed ones that got somewhere
MAX_HISTORY = 6000   # characters of earlier conversation sent along (the model's memory is small)
MAX_MESSAGE = 4000   # characters of any one earlier message


def when(iso: Optional[str]) -> str:
    """'Nov 5, 2026': spelled out, so the number check sees the same digits
    the model is likely to write."""
    if not iso:
        return "no date"
    d = date.fromisoformat(iso[:10])
    return f"{d:%b} {d.day}, {d.year}"


def _count(n: Any, word: str) -> str:
    n = int(n or 0)
    return f"{n} {word}{'' if n == 1 else 's'}"


def _profile_lines(profile: Dict[str, Any]) -> List[str]:
    if not profile:
        return ["No resume uploaded yet."]
    parts = []
    for label, key in (("Name", "name"), ("School", "school"), ("Major", "major")):
        if profile.get(key):
            parts.append(f"{label}: {profile[key]}")
    if profile.get("degree"):
        parts.append(f"Degree: {profile['degree']}")
    if profile.get("grad_month"):
        parts.append(f"Graduates: {month_label(profile['grad_month'])}")
    if profile.get("gpa") is not None:
        parts.append(f"GPA: {profile['gpa']}")
    if profile.get("needs_sponsorship") is not None:
        parts.append(f"Needs visa sponsorship: {'yes' if profile['needs_sponsorship'] else 'no'}")
    lines = [" | ".join(parts)] if parts else []
    if profile.get("skills"):
        lines.append("Skills on resume: " + ", ".join(profile["skills"][:40]))
    lines.append(f"Experience on resume: {_count(profile.get('internships'), 'internship')}, "
                 f"{_count(profile.get('other_roles'), 'other role')} (research, jobs, leadership), "
                 f"{_count(profile.get('projects'), 'project')}")
    for highlight in (profile.get("highlights") or [])[:4]:
        lines.append(f"Resume highlight: {highlight}")
    if profile.get("target_roles"):
        lines.append("Target roles: " + ", ".join(profile["target_roles"]))
    return lines


def _contact(c: Dict[str, Any]) -> str:
    bits = [CONTACT_KINDS.get(c["kind"], "Other")]
    bits.append(f"with {c['name']}" if c["name"] else "no name recorded")
    if c.get("on_date"):
        bits.append(f"on {when(c['on_date'])}")
    line = f"- {c['company']}: " + ", ".join(bits)
    if c["note"]:
        line += f'. Note: "{" ".join(c["note"].split())[:200]}"'
    return line


def facts(store: Store, today: date, settings: Dict[str, Any]) -> str:
    """Everything the chat knows about you, as plain text."""
    apps = store.list_applications()
    contacts = store.list_contacts()
    profile = store.get_profile()
    me = str(profile.get("name") or "").strip()
    ghost_days, stall_days = settings["ghost_days"], settings["stall_days"]
    data = insights.overview(apps, today, ghost_days, stall_days)
    report = insights.ghost_report(apps, today, ghost_days, stall_days, me=me, contacts=contacts)
    c = data["counts"]

    out = ["ABOUT YOU", *_profile_lines(profile), ""]

    out.append("SEARCH SO FAR")
    if not c["applied"]:
        out.append("No applications yet.")
    else:
        def pct(n: int) -> str:
            return f"{round(100 * n / c['applied'])}%"

        out.append(f"{c['applied']} applications to {data['companies']} companies since "
                   f"{when(data['first_applied'])}; {data['active']} still open; {data['saved']} saved but not "
                   f"applied to yet.")
        out.append(f"Heard back: {c['heard']} ({pct(c['heard'])}). Moved forward (assessment or further): "
                   f"{c['forward']} ({pct(c['forward'])}). Interviews: {c['interview']}. Final rounds: "
                   f"{c['final']}. Offers: {c['offer']}.")
        g = data["ghosts"]
        if g["ghost_rate_pct"] is not None:
            out.append(f"Never answered: {g['ghost_rate_pct']}% of the {g['judged']} applications older than "
                       f"{ghost_days} days.")
        t = g["timing"]
        if t.get("median_days") is not None:
            line = f"Reply time: median {t['median_days']} days"
            if t.get("p90_days") is not None:
                line += f"; 9 in 10 answers came within {t['p90_days']} days"
            out.append(line + f" (from {t['samples']} dated replies).")
        for fam in data["families"]:
            out.append(f"{fam['family']} roles: {fam['applied']} applied, {fam['forward']} moved forward "
                       f"({fam['forward_pct']}%).")
    out.append(f"The app counts an application as ghosted after {ghost_days} days with no reply, or "
               f"{stall_days} days of silence after an assessment or interview.")
    out.append("")

    flagged = report["ghosted"] + report["stalled"]
    if flagged:
        out.append("GHOSTED OR STALLED, WITH THE APP'S ADVICE")
        for row in flagged:
            a = row["advice"]
            out.append(f"- {row['company']}, {row['role']}: {LABELS[row['status']]}, no news for "
                       f"{row['days_silent']} days. Advice: {a['label']}. Why: {' '.join(a['why'][1:])}")
        out.append("")
    if report["quiet"]:
        out.append("GOING QUIET (halfway to the cutoff)")
        out.extend(f"- {r['company']}, {r['role']}: {r['days_silent']} days without news" for r in report["quiet"])
        out.append("")

    out.append("PEOPLE YOU KNOW AT COMPANIES")
    if contacts:
        out.extend(_contact(x) for x in contacts)
    else:
        out.append("None recorded.")
    out.append("")

    open_apps = [a for a in apps if a["status"] in OPEN_STAGES or a["status"] == "offer"]
    if open_apps:
        out.append("OPEN APPLICATIONS (newest first)")
        for a in open_apps[:MAX_OPEN]:
            out.append(f"- {a['company']} | {a['role']} | {LABELS[a['status']]} | applied {when(a['applied_on'])} "
                       f"| last news {when(insights.last_activity(a))}")
        if len(open_apps) > MAX_OPEN:
            out.append(f"(and {len(open_apps) - MAX_OPEN} older open applications not listed)")
        out.append("")

    closed = [a for a in apps if a["status"] in CLOSED or a["status"] == "accepted"]
    got_somewhere = [a for a in closed if insights.moved_forward(a)]
    if got_somewhere:
        out.append("CLOSED APPLICATIONS THAT GOT SOMEWHERE")
        for a in got_somewhere[:MAX_CLOSED]:
            out.append(f"- {a['company']} | {a['role']} | {LABELS[a['status']]} after reaching "
                       f"{LABELS[insights.furthest(a)]} | applied {when(a['applied_on'])}")
        out.append("")
    rest = [a for a in closed if not insights.moved_forward(a)]
    if rest:
        tally: Dict[str, int] = {}
        for a in rest:
            tally[LABELS[a["status"]].lower()] = tally.get(LABELS[a["status"]].lower(), 0) + 1
        out.append("Other closed applications: " + ", ".join(f"{n} {label}" for label, n in tally.items()) + ".")
        out.append("")

    checks = store.list_analyses()[:8]
    if checks:
        out.append("ODDS CHECKS (newest first)")
        for check in checks:
            r = check["result"] or {}
            out.append(f"- {check['company']}, {check['role']}: {r.get('band_label', '?')}, fit score "
                       f"{r.get('score', '?')}/100")
    return "\n".join(out).strip()


def build_messages(fact_text: str, history: Sequence[Dict[str, Any]], question: str,
                   today: date) -> List[Dict[str, str]]:
    """The system prompt with the facts, as much recent conversation as fits,
    and the new question."""
    kept: List[Dict[str, str]] = []
    used = 0
    for message in reversed(history):
        content = message["content"][:MAX_MESSAGE]
        if used + len(content) > MAX_HISTORY:
            break
        kept.insert(0, {"role": message["role"], "content": content})
        used += len(content)
    if kept and kept[0]["role"] == "assistant":
        kept.pop(0)   # start the history on a question
    system = SYSTEM.format(today=when(today.isoformat()), facts=fact_text)
    return [{"role": "system", "content": system}, *kept, {"role": "user", "content": question}]


_NUMBER = re.compile(r"(\$\s?)?(?<![A-Za-z\d.])(\d[\d,]*(?:\.\d+)?)([kKmM])?(?![A-Za-z\d])")
_LENGTH = re.compile(r"[\s-]*(day|week)s?\b", re.IGNORECASE)
_LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s+")


def unverified(answer: str, known: str) -> List[str]:
    """Numbers in the answer that appear nowhere in the facts or the
    conversation. The same amount written another way counts as known: 3.8 and
    3.80, $120k and 120,000, 21 days and 3 weeks. List numbering and numbers
    inside words (H-1B, Q3, 401k) are ignored."""
    seen: Set[Decimal] = set()
    seen_days: Set[Decimal] = set()
    for match in _NUMBER.finditer(known):
        seen.add(_value(match))
        days = _days(match, known)
        if days is not None:
            seen_days.add(days)
    out: List[str] = []
    text = _LIST_MARKER.sub("", answer)
    for match in _NUMBER.finditer(text):
        dollars, digits, suffix = match.groups()
        if suffix and not dollars:
            continue
        shown = f"${digits}{suffix}" if suffix else digits.rstrip(",")
        if _value(match) not in seen and _days(match, text) not in seen_days and shown not in out:
            out.append(shown)
    return out


def _value(match: "re.Match[str]") -> Decimal:
    scale = {"k": 1_000, "m": 1_000_000}.get((match[3] or "").lower(), 1)
    return Decimal(match[2].replace(",", "")) * scale      # Decimal: 3.8 == 3.80


def _days(match: "re.Match[str]", text: str) -> Optional[Decimal]:
    """The length in days, if the number is followed by "days" or "weeks"."""
    unit = _LENGTH.match(text, match.end())
    return _value(match) * (7 if unit[1].lower() == "week" else 1) if unit else None
