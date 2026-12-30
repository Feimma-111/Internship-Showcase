"""Reading a resume: the text out of a PDF, Word or text file, then the facts
the odds check needs (school, graduation, GPA, skills, internships, projects).

``read_rules`` works without AI. When the local AI is on, ``merge`` combines
its reading with the rules' one, and anything the AI claims is checked against
the resume text first: a skill or GPA that isn't in the resume is dropped.
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from typing import Any, Dict, List, Optional
from xml.etree import ElementTree

from .models import parse_month
from .skills import canonical, find_skills, mentioned_in

MAX_BYTES = 5 * 1024 * 1024
# A .docx is a zip, and a small one can unpack to gigabytes. A real resume's
# text is well under 1 MB of XML in a few dozen files.
MAX_DOCX_XML = 10 * 1024 * 1024
MAX_DOCX_FILES = 2000


class ResumeError(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    if not data:
        raise ResumeError("the file is empty")
    if len(data) > MAX_BYTES:
        raise ResumeError("the file is over 5 MB; a resume should be much smaller")
    name = filename.lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        text = _pdf_text(data)
    elif name.endswith(".docx") or data[:2] == b"PK":
        text = _docx_text(data)
    elif name.endswith((".txt", ".md", ".text")) or not name.rpartition(".")[1]:
        text = data.decode("utf-8", errors="replace")
    else:
        raise ResumeError("use a PDF, Word (.docx) or text file")
    text = _tidy(text)
    if len(text) < 80:
        raise ResumeError(
            "couldn't find text in that file. If it's a scanned image, export the resume as a PDF from "
            "Word or Google Docs instead"
        )
    return text


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader  # imported here so the rest works without it
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise ResumeError("the PDF is password-protected") from exc
        pages = []
        for page in reader.pages[:6]:
            try:
                pages.append(page.extract_text(extraction_mode="layout") or "")
            except Exception:
                pages.append(page.extract_text() or "")
        return "\n".join(pages)
    except (PyPdfError, ValueError, KeyError) as exc:
        raise ResumeError("couldn't read that PDF") from exc


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if len(zf.infolist()) > MAX_DOCX_FILES:
                raise ResumeError("that Word file has far more inside than a resume should")
            with zf.open("word/document.xml") as part:
                xml = part.read(MAX_DOCX_XML + 1)   # counts what's really unpacked, not what the file claims
        if len(xml) > MAX_DOCX_XML:
            raise ResumeError("that Word file is far larger inside than a resume should be")
        root = ElementTree.fromstring(xml)
    except (zipfile.BadZipFile, zlib.error, KeyError, EOFError, RuntimeError, ElementTree.ParseError) as exc:
        raise ResumeError("couldn't read that Word file") from exc   # RuntimeError: password-protected
    lines = []
    for para in root.iter(f"{_W}p"):
        parts = []
        for node in para.iter():
            if node.tag == f"{_W}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{_W}tab":
                parts.append("\t")
        lines.append("".join(parts))
    return "\n".join(lines)


def _tidy(text: str) -> str:
    text = text.replace("\r", "\n").replace(" ", " ").replace("", "•")
    lines = [re.sub(r"[ \t]{3,}", "   ", line.rstrip()) for line in text.split("\n")]
    out: List[str] = []
    for line in lines:
        if line.strip() or (out and out[-1].strip()):
            out.append(line)
    return "\n".join(out).strip()


# ------------------------------------------------------------------ rules

_SECTION = re.compile(
    r"^\s*(education|experience|work experience|professional experience|employment|projects?|personal projects|"
    r"technical projects|skills|technical skills|leadership|activities|awards|honors|certifications|"
    r"publications|research|research experience|involvement|coursework|relevant coursework)\s*:?\s*$",
    re.IGNORECASE,
)
_BULLET = re.compile(r"^\s*([•●▪◦‣\-*–·]|\d+\.)\s+")
_DEGREE = re.compile(
    r"(?<![A-Za-z])(Ph\.?\s?D\.?|[Dd]octor(?:ate)?|M\.\s?S\.?|MS|M\.?\s?Eng\.?|[Mm]aster(?:'?s)?|MBA|B\.\s?S\.?|BS|"
    r"B\.\s?A\.?|BA|B\.?\s?Eng\.?|B\.?\s?Sc\.?|[Bb]achelor(?:'?s)?|[Aa]ssociate(?:'?s)?)(?![A-Za-z])"
)
_MAJOR_AFTER_DEGREE = re.compile(
    r"\s*(?:of\s+[A-Z]\w+\s+)?(?:degree\s+)?(?:in|of|,)?\s*([A-Z][A-Za-z&]+(?:\s+(?:and\s+|&\s+)?[A-Z][A-Za-z&]+){0,3})"
)


def sections(text: str) -> Dict[str, List[str]]:
    """Lines grouped under the resume's headings ("Experience", "Projects"...)."""
    out: Dict[str, List[str]] = {"header": []}
    current = "header"
    for line in text.split("\n"):
        m = _SECTION.match(line)
        if m and len(line.strip()) < 40:
            key = m[1].lower()
            current = (
                "experience" if "experience" in key or key == "employment" else
                "projects" if "project" in key else
                "skills" if "skill" in key else key
            )
            out.setdefault(current, [])
            continue
        if line.strip():
            out.setdefault(current, []).append(line.strip())
    return out


def degree_level(text: str) -> Optional[str]:
    m = _DEGREE.search(text or "")
    if not m:
        return None
    word = m[1].lower().replace(".", "").replace(" ", "")
    if word.startswith(("phd", "doctor")):
        return "phd"
    if word.startswith(("ms", "meng", "master", "mba")):
        return "master"
    if word.startswith("associate"):
        return "associate"
    return "bachelor"


def read_rules(text: str) -> Dict[str, Any]:
    """What the resume says, read with patterns only (no AI)."""
    parts = sections(text)
    education = "\n".join(parts.get("education", [])) or text
    header = parts.get("header", [])

    name = None
    for line in header[:3]:
        words = line.split()
        if 2 <= len(words) <= 4 and not re.search(r"[\d@|/:]", line) and all(w[:1].isupper() for w in words):
            name = line.strip()
            break

    school = None
    for line in education.split("\n"):
        m = re.search(r"([A-Z][\w.&' -]*(University|College|Institute of Technology|Institute|Polytechnic)"
                      r"(?: of [A-Z][\w&' -]*)?|University of [A-Z][\w&' -]*)", line)
        if m:
            school = re.split(r"\s{2,}|\t| – | — | - |,", m[1].strip())[0].strip()
            break

    major = None
    m = _DEGREE.search(education)
    if m:
        after = _MAJOR_AFTER_DEGREE.match(education, m.end())
        if after and not re.match(r"(GPA|Expected|Minor)\b", after[1]):
            major = re.sub(r"\s+(GPA|Expected|Minor)\b.*$", "", after[1]).strip()

    grad = None
    m = re.search(
        r"(?:expected|anticipated|graduat\w*|class of|exp\.?)\s*:?\s*((?:[A-Za-z]{3,9}\.?\s+)?'?\d{2,4})",
        education, re.IGNORECASE,
    )
    if m:
        grad = parse_month(m[1])
    if not grad:
        months = re.findall(r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+20\d{2})", education)
        if months:
            grad = max(filter(None, (parse_month(x) for x in months)), default=None)

    gpa = None
    m = re.search(r"GPA\s*:?\s*([0-4]\.\d{1,2})|([0-4]\.\d{1,2})\s*/\s*4\.0+", text, re.IGNORECASE)
    if m:
        gpa = float(m[1] or m[2])

    experience = parts.get("experience", [])
    titles = [l for l in experience if not _BULLET.match(l) and len(l) < 140]
    roles = {l.lower() for l in titles}
    internships = len({l for l in roles if re.search(r"\b(intern(ship)?|co-?op)\b", l, re.IGNORECASE)})
    projects = [l for l in parts.get("projects", []) if not _BULLET.match(l) and len(l) < 140]

    return {
        "name": name,
        "school": school,
        "degree": degree_level(education),
        "major": major,
        "grad_month": grad,
        "gpa": gpa,
        "skills": find_skills(text),
        "internships": internships,
        "other_roles": len(roles) - internships,
        "projects": len(projects),
        "experiences": [],
        "project_list": [],
        "highlights": quantified_bullets(text),
    }


def quantified_bullets(text: str, limit: int = 6) -> List[str]:
    """Resume bullets with a measurable result (a number or percentage) --
    the lines worth showing off."""
    out = []
    for line in text.split("\n"):
        if not _BULLET.match(line):
            continue
        body = _BULLET.sub("", line).strip()
        if 40 <= len(body) <= 260 and re.search(r"\d+\s*%|\$\s?\d|\b\d{2,}[kKmM+]?\b|\b\d+x\b", body):
            out.append(body)
    out.sort(key=lambda b: (-bool(re.search(r"%|\$|\bx\b", b)), len(b)))
    return out[:limit]


# ------------------------------------------------------------------ AI + rules

def _in_text(value: Any, text: str) -> bool:
    return bool(value) and str(value).lower() in text.lower()


def merge(rules: Dict[str, Any], ai: Optional[Dict[str, Any]], text: str) -> Dict[str, Any]:
    """The rules' reading, improved by the AI's where the AI's is supported by
    the resume text. AI-only skills need to be mentioned in the resume."""
    if not ai:
        return rules
    out = dict(rules)
    for key in ("name", "school", "major"):
        if _in_text(ai.get(key), text):
            out[key] = str(ai[key]).strip()
    if ai.get("degree"):
        out["degree"] = degree_level(str(ai["degree"])) or out["degree"]
    grad = parse_month(str(ai.get("graduation") or ""))
    if grad and grad[:4] in text:
        out["grad_month"] = grad
    gpa = ai.get("gpa")
    if isinstance(gpa, (int, float)) and 0 < gpa <= 4.0 and f"{gpa}" in text:
        out["gpa"] = float(gpa)

    skills = list(rules["skills"])
    for raw in ai.get("skills") or []:
        name = canonical(str(raw))
        if name.lower() not in {s.lower() for s in skills} and len(name) <= 30 and mentioned_in(name, text):
            skills.append(name)
    out["skills"] = skills

    experiences = []
    for exp in ai.get("experiences") or []:
        if not isinstance(exp, dict) or not _in_text(exp.get("organization"), text):
            continue
        experiences.append({
            "title": str(exp.get("title") or "").strip(),
            "organization": str(exp.get("organization")).strip(),
            "dates": str(exp.get("dates") or "").strip(),
            "internship": bool(exp.get("is_internship")),
        })
    if experiences:
        out["experiences"] = experiences
        out["internships"] = max(rules["internships"], sum(e["internship"] for e in experiences))
        out["other_roles"] = max(rules["other_roles"], sum(not e["internship"] for e in experiences))

    projects = [
        {"name": str(p.get("name")).strip(), "technologies": [canonical(str(t)) for t in p.get("technologies") or []][:8]}
        for p in ai.get("projects") or [] if isinstance(p, dict) and _in_text(p.get("name"), text)
    ]
    if projects:
        out["project_list"] = projects
        out["projects"] = max(rules["projects"], len(projects))

    highlights = [str(h).strip() for h in ai.get("highlights") or [] if _supported(str(h), text)]
    if highlights:
        out["highlights"] = highlights[:6]
    return out


def _supported(sentence: str, text: str) -> bool:
    """A highlight the AI picked counts only if every number in it is in the
    resume (it may shorten a bullet, but not invent results)."""
    numbers = re.findall(r"\d+(?:\.\d+)?", sentence)
    return bool(sentence) and len(sentence) <= 260 and all(n in text for n in numbers)


# The parts of a profile the resume provides. Fields only you can answer
# (sponsorship, target roles) are kept when a new resume is uploaded.
RESUME_FIELDS = ("name", "school", "degree", "major", "grad_month", "gpa", "skills", "internships", "other_roles",
                 "projects",
                 "experiences", "project_list", "highlights")


def profile_from(parsed: Dict[str, Any], previous: Dict[str, Any]) -> Dict[str, Any]:
    profile = {k: v for k, v in previous.items() if k not in RESUME_FIELDS}
    for key in RESUME_FIELDS:
        profile[key] = parsed.get(key)
    profile.setdefault("needs_sponsorship", None)
    profile.setdefault("target_roles", [])
    return profile
