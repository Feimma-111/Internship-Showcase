"""The odds check: how well you fit one internship, and an honest verdict.

How it decides
--------------
1. **Requirements.** The posting is read into required and preferred skills,
   a GPA cutoff, a graduation window, degree levels, majors and sponsorship.
   The AI does this when it's on; rules do it otherwise. Whatever the AI says
   must be supported by the posting's text (a GPA cutoff has to appear in it,
   a required skill has to be mentioned in it).
2. **Hard requirements** (graduation date, GPA cutoff, sponsorship, degree
   level). Missing one usually means an automatic rejection, so any failure
   caps the verdict at "Long shot" whatever else is true.
3. **Fit score** out of 100, from four parts with fixed weights:
       required skills 45 · preferred skills 10 · experience 25 · education 20
   Experience counts internships most (10 points each, up to 2), then other
   roles like research or part-time jobs (5 each, up to 2), then projects
   (2.5 each, up to 4).
4. **Verdict.** The score sets a band, which the company's selectivity can
   lower: at very selective companies even a strong fit is a reach for most.
5. **Your track record**, from your own applications: how often roles like
   this one, and this company, have answered you. Shown beside the verdict as
   a reality check; it doesn't change the score.

None of this is a probability; nobody outside the company knows that. It's a
consistent, explainable read of fit, the same every time for the same inputs.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

from . import insights
from .models import month_label, parse_month
from .skills import find_skills, has_skill, mentioned_in, normalize_requested

WEIGHTS = {"required": 45, "preferred": 10, "experience": 25, "education": 20}

BANDS = [
    ("strong", "Strong shot", 75),
    ("competitive", "Competitive", 60),
    ("reach", "Reach", 45),
    ("long_shot", "Long shot", 0),
]
BAND_INDEX = {key: i for i, (key, _, _) in enumerate(BANDS)}
BAND_LABEL = {key: label for key, label, _ in BANDS}

SELECTIVITY = {
    "typical": "Typical",
    "selective": "Selective",
    "elite": "Very selective",
}

# A starting guess at selectivity from the company name. You can change it on
# every check; it's here so the common cases aren't forgotten.
ELITE_COMPANIES = [
    "google", "alphabet", "deepmind", "meta", "facebook", "apple", "amazon", "microsoft", "netflix", "nvidia",
    "openai", "anthropic", "stripe", "databricks", "airbnb", "uber", "linkedin", "palantir", "tesla", "spacex",
    "jane street", "citadel", "two sigma", "hudson river trading", "hrt", "jump trading", "d. e. shaw", "de shaw",
    "d.e. shaw", "optiver", "imc", "susquehanna", "sig", "five rings", "drw", "akuna", "virtu", "tower research",
    "goldman sachs", "morgan stanley", "jpmorgan", "j.p. morgan", "blackstone", "mckinsey", "bain", "boston consulting",
    "bcg", "ramp", "figma", "scale ai", "roblox", "snowflake", "coinbase", "robinhood", "pinterest", "snap",
]
SELECTIVE_COMPANIES = [
    "salesforce", "adobe", "oracle", "ibm", "intel", "amd", "qualcomm", "cisco", "vmware", "intuit", "paypal",
    "doordash", "lyft", "spotify", "shopify", "atlassian", "dropbox", "twilio", "cloudflare", "datadog",
    "mongodb", "bloomberg", "capital one", "visa", "mastercard", "american express", "bank of america",
    "citi", "wells fargo", "blackrock", "fidelity", "deloitte", "accenture", "pwc", "ey", "kpmg", "lockheed",
    "boeing", "northrop", "raytheon", "workday", "servicenow", "zoom", "reddit", "duolingo", "instacart",
]


def guess_selectivity(company: str) -> str:
    name = company.strip().lower()
    if not name:
        return "typical"
    for listed in ELITE_COMPANIES:
        if re.search(rf"(?<![a-z]){re.escape(listed)}(?![a-z])", name):
            return "elite"
    for listed in SELECTIVE_COMPANIES:
        if re.search(rf"(?<![a-z]){re.escape(listed)}(?![a-z])", name):
            return "selective"
    return "typical"


# ------------------------------------------------------------------ requirements

_PREFERRED_HEADING = re.compile(
    r"^\W*(preferred|nice[- ]to[- ]have|bonus|pluses|desired|preferred qualifications|additional qualifications|"
    r"it'?s a plus|extra credit|ideal(ly)?)\b", re.IGNORECASE)
_REQUIRED_HEADING = re.compile(
    r"^\W*(requirements?|required|minimum qualifications|basic qualifications|qualifications|what you('| wi)ll need|"
    r"must[- ]haves?|who you are|what we're looking for|you have|about you)\b", re.IGNORECASE)
_OTHER_HEADING = re.compile(
    r"^\W*(about (the|us|our)|responsibilities|what you('| wi)ll do|benefits|perks|compensation|pay|salary|"
    r"equal opportunity|eeo|the team|our team|location)\b", re.IGNORECASE)
_PREFERRED_LINE = re.compile(r"preferred|a plus|nice to have|bonus|is a plus|are a plus|ideally|desired", re.IGNORECASE)

_NOT = r"(?:not|unable to|cannot|can't|won't|will not|does not|do not|is not able to|are not able to)"
_SPONSOR_NO = re.compile(
    rf"{_NOT}\s+(?:be\s+able\s+to\s+)?(?:currently\s+)?sponsor|"
    rf"{_NOT}\s+(?:be\s+able\s+to\s+)?(?:provide|offer|support)\s+(?:\w+\s+){{0,3}}sponsorship|"
    r"without\s+(?:the\s+)?(?:need\s+for\s+)?(?:current\s+or\s+future\s+)?(?:employer\s+|visa\s+|employment\s+)*"
    r"sponsorship|no\s+(?:visa\s+)?sponsorship|sponsorship\s+(?:is\s+)?not\s+(?:available|offered|provided)|"
    r"must\s+be\s+(?:a\s+)?(?:u\.?s\.?\s+)?citizen|security clearance",
    re.IGNORECASE)
_SPONSOR_YES = re.compile(
    r"(will|can|do|does|able to)\s+(provide\s+|offer\s+)?sponsor|sponsorship\s+(is\s+)?(available|provided|offered)|"
    r"visa sponsorship available|open to sponsoring", re.IGNORECASE)

_MAJORS = [
    "Computer Science", "Computer Engineering", "Software Engineering", "Electrical Engineering",
    "Electrical and Computer Engineering", "Data Science", "Mathematics", "Applied Mathematics", "Statistics",
    "Physics", "Information Systems", "Information Science", "Information Technology", "Economics", "Finance",
    "Accounting", "Business", "Mechanical Engineering", "Industrial Engineering", "Operations Research",
    "Cognitive Science", "Design", "Human-Computer Interaction", "Engineering",
]


_GENERIC_MAJOR = re.compile(r"related|equivalent|similar|field|discipline|technical|quantitative|\bstem\b", re.IGNORECASE)
_FLEXIBLE_MAJOR = re.compile(r"related (field|discipline|area|major)|equivalent|similar (field|major)|such as", re.IGNORECASE)


def split_preferred(text: str) -> Dict[str, str]:
    """The posting split into the parts that state requirements and the parts
    that state nice-to-haves. Sections like benefits are left out."""
    mode = "required"
    req: List[str] = []
    pref: List[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        short = len(stripped) < 60
        if short and _PREFERRED_HEADING.match(stripped):
            mode = "preferred"
            continue
        if short and _REQUIRED_HEADING.match(stripped):
            mode = "required"
            continue
        if short and _OTHER_HEADING.match(stripped):
            mode = "other"
            continue
        if mode == "preferred" or _PREFERRED_LINE.search(stripped):
            pref.append(stripped)
        elif mode == "required":
            req.append(stripped)
        else:
            req.append(stripped)  # skills named under "What you'll do" still matter
    return {"required": "\n".join(req), "preferred": "\n".join(pref)}


def read_rules(text: str) -> Dict[str, Any]:
    """Requirements read from the posting with patterns only."""
    parts = split_preferred(text)
    required = find_skills(parts["required"])
    preferred = [s for s in find_skills(parts["preferred"]) if s not in required]

    min_gpa = None
    m = re.search(r"(?:GPA|grade point average)[^.\n]{0,40}?([2-4]\.\d{1,2})|([2-4]\.\d{1,2})\s*(?:/\s*4\.0+\s*)?"
                  r"(?:GPA|cumulative|or (?:higher|above|better)|\+)", text, re.IGNORECASE)
    if m:
        min_gpa = float(m[1] or m[2])

    earliest = latest = None
    month = r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+\d{4}|(?:spring|summer|fall|winter)\s+\d{4}|\d{4})"
    m = re.search(rf"graduat\w*[^.\n]{{0,40}}?(?:between|from)\s+{month}\s*(?:and|to|-|–|through)\s*{month}", text,
                  re.IGNORECASE)
    if m:
        earliest, latest = parse_month(m[1]), parse_month(m[2])
    else:
        m = re.search(rf"graduat\w*[^.\n]{{0,40}}?(?:by|before|no later than)\s+{month}", text, re.IGNORECASE)
        if m:
            latest = parse_month(m[1])
        m = re.search(rf"graduat\w*[^.\n]{{0,40}}?(?:after|no earlier than)\s+{month}", text, re.IGNORECASE)
        if m:
            earliest = parse_month(m[1])
        m = re.search(r"class of\s+(\d{4})", text, re.IGNORECASE)
        if m and not (earliest or latest):
            earliest, latest = f"{m[1]}-01", f"{m[1]}-12"

    degrees = []
    for level, pattern in (("bachelor", r"bachelor|\bB\.?S\.?\b|\bB\.?A\.?\b|undergrad"),
                           ("master", r"master|\bM\.?S\.?\b"), ("phd", r"ph\.?\s?d|doctora")):
        if re.search(pattern, text, re.IGNORECASE):
            degrees.append(level)

    majors = [mj for mj in _MAJORS if re.search(rf"\b{re.escape(mj)}\b", text, re.IGNORECASE)]
    if "Engineering" in majors and len(majors) > 1:
        majors.remove("Engineering")

    majors_flexible = bool(majors) and bool(_FLEXIBLE_MAJOR.search(text))

    sponsorship = "not_mentioned"
    if _SPONSOR_NO.search(text):
        sponsorship = "not_available"
    elif _SPONSOR_YES.search(text):
        sponsorship = "available"

    years = None
    m = re.search(r"(\d+)\+?\s*(?:or more\s*)?years?\s+of\s+(?:professional\s+|relevant\s+|industry\s+|work\s+)?"
                  r"experience", text, re.IGNORECASE)
    if m and int(m[1]) <= 10:
        years = int(m[1])

    return {
        "company": None, "role": None, "required_skills": required, "preferred_skills": preferred,
        "min_gpa": min_gpa, "grad_earliest": earliest, "grad_latest": latest, "degree_levels": degrees,
        "majors": majors, "majors_flexible": majors_flexible, "sponsorship": sponsorship,
        "min_years_experience": years,
    }


def merge_ai(rules: Dict[str, Any], ai: Optional[Dict[str, Any]], text: str) -> Dict[str, Any]:
    """The rules' requirements, refined by the AI's reading where the posting
    backs it up. The AI is better at telling required from preferred, so its
    split wins for skills both found."""
    if not ai:
        return rules
    out = dict(rules)
    for key in ("company", "role"):
        value = ai.get(key)
        if value and str(value).strip().lower() in text.lower():
            out[key] = str(value).strip()

    def verified(phrases: Sequence[str]) -> List[str]:
        return [s for s in normalize_requested(phrases) if mentioned_in(s, text) or len(s.split()) <= 3
                and all(w.lower() in text.lower() for w in s.split())]

    ai_required = verified(ai.get("required_skills") or [])
    ai_preferred = [s for s in verified(ai.get("preferred_skills") or []) if s not in ai_required]
    if ai_required or ai_preferred:
        required = list(ai_required)
        for s in rules["required_skills"]:
            if s not in required and s not in ai_preferred:
                required.append(s)
        preferred = [s for s in ai_preferred + rules["preferred_skills"] if s not in required]
        out["required_skills"] = required
        out["preferred_skills"] = list(dict.fromkeys(preferred))

    gpa = ai.get("min_gpa")
    if isinstance(gpa, (int, float)) and 2.0 <= gpa <= 4.0 and f"{gpa}" in text:
        out["min_gpa"] = float(gpa)
    for src, dst in (("graduation_earliest", "grad_earliest"), ("graduation_latest", "grad_latest")):
        month = parse_month(str(ai.get(src) or ""))
        if month and month[:4] in text:
            out[dst] = month
    degrees = [d for d in ai.get("degree_levels") or [] if d in ("bachelor", "master", "phd")]
    if degrees:
        out["degree_levels"] = degrees
    majors = [str(m).strip().title() for m in ai.get("majors") or []
              if str(m).strip().lower() in text.lower() and not _GENERIC_MAJOR.search(str(m))]
    if majors:
        out["majors"] = list(dict.fromkeys(majors))
    # Sponsorship: trust the rules when they found an explicit statement; the
    # AI only fills in when the rules found nothing.
    if rules["sponsorship"] == "not_mentioned" and ai.get("sponsorship") in ("available", "not_available") \
            and re.search(r"sponsor|authoriz|citizen|visa", text, re.IGNORECASE):
        out["sponsorship"] = ai["sponsorship"]
    return out


# ------------------------------------------------------------------ scoring

def _gate(key: str, label: str, status: str, detail: str) -> Dict[str, str]:
    return {"key": key, "label": label, "status": status, "detail": detail}


def hard_requirements(profile: Dict[str, Any], req: Dict[str, Any]) -> List[Dict[str, str]]:
    gates = []
    grad = profile.get("grad_month")
    lo, hi = req.get("grad_earliest"), req.get("grad_latest")
    if lo or hi:
        window = (f"{month_label(lo)} – {month_label(hi)}" if lo and hi else
                  f"by {month_label(hi)}" if hi else f"from {month_label(lo)}")
        if not grad:
            gates.append(_gate("graduation", "Graduation date", "unknown",
                               f"Posting wants graduation {window}. Add your graduation date on the Resume page."))
        elif (lo and grad < lo) or (hi and grad > hi):
            gates.append(_gate("graduation", "Graduation date", "fail",
                               f"You graduate {month_label(grad)}; the posting wants {window}."))
        else:
            gates.append(_gate("graduation", "Graduation date", "pass",
                               f"You graduate {month_label(grad)}, inside {window}."))

    cutoff = req.get("min_gpa")
    if cutoff:
        gpa = profile.get("gpa")
        if gpa is None:
            gates.append(_gate("gpa", "GPA cutoff", "unknown",
                               f"Posting asks for a {cutoff:.1f}+ GPA. Your GPA isn't on your profile."))
        elif gpa < cutoff:
            gates.append(_gate("gpa", "GPA cutoff", "fail", f"Your {gpa:.2f} is under the {cutoff:.1f} cutoff."))
        else:
            gates.append(_gate("gpa", "GPA cutoff", "pass", f"Your {gpa:.2f} meets the {cutoff:.1f} cutoff."))

    needs = profile.get("needs_sponsorship")
    sponsor = req.get("sponsorship", "not_mentioned")
    if needs:
        if sponsor == "not_available":
            gates.append(_gate("sponsorship", "Visa sponsorship", "fail",
                               "You need sponsorship and the posting says it won't sponsor."))
        elif sponsor == "available":
            gates.append(_gate("sponsorship", "Visa sponsorship", "pass", "The posting says it sponsors."))
        else:
            gates.append(_gate("sponsorship", "Visa sponsorship", "unknown",
                               "The posting doesn't say whether it sponsors. Worth asking a recruiter."))
    elif needs is False and sponsor == "not_available":
        gates.append(_gate("sponsorship", "Visa sponsorship", "pass",
                           "The posting won't sponsor, but you don't need sponsorship."))
    elif needs is None and sponsor == "not_available":
        gates.append(_gate("sponsorship", "Visa sponsorship", "unknown",
                           "The posting won't sponsor. Set on the Resume page whether you need sponsorship."))

    levels = req.get("degree_levels") or []
    mine = profile.get("degree")
    if levels and "bachelor" not in levels and mine:
        if mine in levels or (mine == "phd" and "master" in levels):
            gates.append(_gate("degree", "Degree level", "pass", f"The posting is for {', '.join(levels)} students."))
        else:
            gates.append(_gate("degree", "Degree level", "fail",
                               f"The posting is for {' or '.join(levels)} students; you're in a {mine}'s program."))
    return gates


def _coverage(names: Sequence[str], profile: Dict[str, Any], resume_text: str) -> List[Dict[str, Any]]:
    skills = profile.get("skills") or []
    return [{"name": n, "have": has_skill(n, skills, resume_text)} for n in names]


def score(profile: Dict[str, Any], req: Dict[str, Any], resume_text: str, selectivity: str,
          history: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    required = _coverage(req.get("required_skills") or [], profile, resume_text)
    preferred = _coverage(req.get("preferred_skills") or [], profile, resume_text)
    parts = []

    def part(key: str, label: str, fraction: float, detail: str) -> None:
        points = round(WEIGHTS[key] * max(0.0, min(1.0, fraction)), 1)
        parts.append({"key": key, "label": label, "points": points, "max": WEIGHTS[key], "detail": detail})

    if required:
        have = sum(s["have"] for s in required)
        part("required", "Required skills", have / len(required), f"You show {have} of {len(required)}.")
    else:
        part("required", "Required skills", 0.6, "The posting names no specific skills, so this is neutral.")
    if preferred:
        have = sum(s["have"] for s in preferred)
        part("preferred", "Preferred skills", have / len(preferred), f"You show {have} of {len(preferred)}.")
    else:
        part("preferred", "Preferred skills", 0.6, "No preferred skills listed, so this is neutral.")

    internships = int(profile.get("internships") or 0)
    other = int(profile.get("other_roles") or 0)
    projects = int(profile.get("projects") or 0)
    # Internships count most; research or other jobs next; projects least.
    exp_points = min(1.0, (min(internships, 2) * 10 + min(other, 2) * 5 + min(projects, 4) * 2.5) / WEIGHTS["experience"])
    plural = lambda n, word: f"{n} {word}{'s' if n != 1 else ''}"
    detail = (f"{plural(internships, 'internship')}, {plural(other, 'other role')} (research, jobs, leadership) "
              f"and {plural(projects, 'project')} on your resume.")
    years = req.get("min_years_experience")
    if years and internships == 0:
        exp_points *= 0.6
        detail += f" The posting asks for {years:g}+ years of experience."
    part("experience", "Experience", exp_points, detail)

    gpa = profile.get("gpa")
    gpa_frac = (0.58 if gpa is None else 1.0 if gpa >= 3.8 else 0.85 if gpa >= 3.5 else 0.65 if gpa >= 3.2
                else 0.5 if gpa >= 3.0 else 0.25)
    majors = req.get("majors") or []
    my_major = (profile.get("major") or "").lower()
    if not majors:
        major_frac, major_note = 0.75, "No specific major required."
    elif not my_major:
        major_frac, major_note = 0.5, "Add your major to check it against the posting."
    elif any(m.lower() in my_major or my_major in m.lower() for m in majors):
        major_frac, major_note = 1.0, "Your major is one they list."
    elif req.get("majors_flexible"):
        major_frac, major_note = 0.6, f"They list {', '.join(majors[:3])} or related fields; yours may count."
    else:
        major_frac, major_note = 0.25, f"They list {', '.join(majors[:3])}; your major isn't one of them."
    gpa_note = "GPA not on your profile." if gpa is None else f"GPA {gpa:.2f}."
    part("education", "Education", (12 * gpa_frac + 8 * major_frac) / WEIGHTS["education"], f"{gpa_note} {major_note}")

    total = round(sum(p["points"] for p in parts))
    gates = hard_requirements(profile, req)
    failed = [g for g in gates if g["status"] == "fail"]

    band = next(key for key, _, floor in BANDS if total >= floor)
    reasons = [f"A fit score of {total} out of 100 starts at {BAND_LABEL[band]}."]
    if selectivity == "elite":
        lowered = BANDS[min(len(BANDS) - 1, BAND_INDEX[band] + 1)][0]
        if lowered != band:
            reasons.append(f"Very selective company: lowered to {BAND_LABEL[lowered]}.")
        band = lowered
    elif selectivity == "selective" and total < 85 and band != "long_shot":
        band = BANDS[BAND_INDEX[band] + 1][0]
        reasons.append(f"Selective company: lowered to {BAND_LABEL[band]}.")
    if failed:
        band = "long_shot"
        reasons.append("A hard requirement isn't met, which usually means an automatic rejection.")

    return {
        "score": total,
        "band": band,
        "band_label": BAND_LABEL[band],
        "reasons": reasons,
        "selectivity": selectivity,
        "gates": gates,
        "parts": parts,
        "skills": {"required": required, "preferred": preferred},
        "history": history or {},
    }


def track_record(apps: Sequence[Dict[str, Any]], company: str, role: str) -> Dict[str, Any]:
    """How roles like this one, and this company, have gone for you before."""
    family = insights.role_family(role) if role else None
    applied = [a for a in apps if a["status"] != "saved" and a.get("applied_on")]
    out: Dict[str, Any] = {"family": family}
    if family:
        same = [a for a in applied if insights.role_family(a["role"]) == family]
        out["family_applied"] = len(same)
        out["family_heard"] = sum(insights.heard_back(a) for a in same)
        out["family_forward"] = sum(insights.moved_forward(a) for a in same)
        if same:
            out["family_forward_pct"] = round(100 * out["family_forward"] / len(same))
    if company:
        name = company.strip().lower()
        out["company_history"] = [insights.summary_row(a) for a in applied if a["company"].strip().lower() == name]
    return out


def points_for_and_against(result: Dict[str, Any]) -> Dict[str, List[str]]:
    """The result's strengths and gaps as plain sentences, most important first."""
    required = result["skills"]["required"]
    have = [s["name"] for s in required if s["have"]]
    missing = [s["name"] for s in required if not s["have"]]
    missing_pref = [s["name"] for s in result["skills"]["preferred"] if not s["have"]]
    have_pref = [s["name"] for s in result["skills"]["preferred"] if s["have"]]
    parts = {p["key"]: p for p in result["parts"]}

    strengths: List[str] = []
    gaps: List[str] = []
    for g in result["gates"]:
        if g["status"] == "fail":
            gaps.append(f"Hard requirement not met: {g['detail']}")
    if have:
        strengths.append(f"Your resume shows {len(have)} of the {len(required)} required skills: {', '.join(have)}.")
    if missing:
        gaps.append(f"Required skills your resume doesn't show: {', '.join(missing)}.")
    exp = parts["experience"]
    (strengths if exp["points"] >= 0.6 * exp["max"] else gaps).append(f"Experience: {exp['detail']}")
    for g in result["gates"]:
        if g["status"] == "pass":
            strengths.append(g["detail"])
        elif g["status"] == "unknown":
            gaps.append(f"Unclear: {g['detail']}")
    edu = parts["education"]
    (strengths if edu["points"] >= 0.75 * edu["max"] else gaps).append(f"Education: {edu['detail']}")
    if have_pref:
        strengths.append(f"Preferred skills you show: {', '.join(have_pref)}.")
    if missing_pref:
        gaps.append(f"Preferred skills your resume doesn't show: {', '.join(missing_pref)}.")
    return {"strengths": strengths, "gaps": gaps}


def facts(result: Dict[str, Any], company: str, role: str) -> str:
    """The odds check as a fact sheet for the AI's write-up. Strengths and
    gaps are listed already, so a small model only has to explain them."""
    sides = points_for_and_against(result)
    lines = [
        f"Internship: {role or 'unknown role'} at {company or 'unknown company'}.",
        f"VERDICT (already decided; don't change it): {result['band_label']}. "
        f"Fit score {result['score']} out of 100.",
    ]
    lines += [f"How the verdict was reached: {r}" for r in result["reasons"]]
    lines.append("")
    lines.append("STRENGTHS (in the student's favor, most important first):")
    lines += [f"- {x}" for x in sides["strengths"]] or ["- none"]
    lines.append("")
    lines.append("GAPS (against the student, most important first):")
    lines += [f"- {x}" for x in sides["gaps"]] or ["- none"]
    lines.append("")
    lines.append("CONTEXT:")
    lines.append(f"- Company selectivity: {SELECTIVITY.get(result['selectivity'], result['selectivity'])}.")
    h = result.get("history") or {}
    if h.get("family_applied"):
        lines.append(f"- Their track record in {h['family']} roles: {h['family_forward']} of {h['family_applied']} "
                     f"applications moved forward ({h.get('family_forward_pct', 0)}%).")
    for past in h.get("company_history") or []:
        lines.append(f"- They applied to {past['company']} before ({past['role']}): furthest stage "
                     f"{past['furthest_label']}, now {past['status']}.")
    return "\n".join(lines)


def template_summary(result: Dict[str, Any]) -> Dict[str, Any]:
    """A plain write-up built from the result alone, for when the AI is off."""
    sides = points_for_and_against(result)
    missing = [s["name"] for s in result["skills"]["required"] if not s["have"]]
    failed = [g for g in result["gates"] if g["status"] == "fail"]

    steps = []
    if failed:
        steps.append("Unless you can fix the failed requirement, your time is better spent on other postings.")
    if missing:
        steps.append(f"If you've used {missing[0]}, say so on your resume; if not, a small project with it closes the gap.")
    if result["selectivity"] != "typical":
        steps.append("Look for a referral: at selective companies it's the most reliable way past the resume screen.")
    if not steps:
        steps.append("Apply soon: postings like this fill on a rolling basis.")

    headline = {
        "strong": "You fit this posting well, so it's worth applying.",
        "competitive": "You're a competitive applicant here, but not a standout.",
        "reach": "This is a reach: you meet part of what they want.",
        "long_shot": "This is a long shot as things stand.",
    }[result["band"]]
    return {"headline": headline, "strengths": sides["strengths"][:3] or ["You meet the posting's basic profile."],
            "gaps": sides["gaps"][:3] or ["No clear gaps against what the posting lists."], "next_steps": steps[:3]}
