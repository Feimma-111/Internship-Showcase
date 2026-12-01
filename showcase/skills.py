"""Finding skills in resumes and job descriptions, without AI.

Each skill has a canonical name, the ways it gets written, and the skills it
implies (a Django project shows Python). Matching is deterministic so the same
resume and posting always give the same answer, and the AI's suggestions are
checked against it: a skill the AI says you have only counts if your resume
actually mentions it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Pattern, Sequence, Set, Tuple


@dataclass
class Skill:
    name: str
    group: str
    aliases: Tuple[str, ...] = ()
    implies: Tuple[str, ...] = ()
    case_sensitive: bool = False
    # A raw regex when the plain name is too noisy ("Go", "R", "Excel").
    pattern: Optional[str] = None
    regex: Pattern[str] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if self.pattern:
            body = self.pattern
        else:
            words = sorted({self.name, *self.aliases}, key=len, reverse=True)
            body = "|".join(_escape(w) for w in words)
        flags = 0 if self.case_sensitive else re.IGNORECASE
        self.regex = re.compile(rf"(?<![A-Za-z0-9+#.])(?:{body})(?![A-Za-z0-9+#])", flags)


def _escape(word: str) -> str:
    # Let "Node.js" also match "NodeJS"/"Node js", and spaces match hyphens.
    out = re.escape(word)
    out = out.replace(r"\.js", r"(?:\.?\s?js)").replace(r"\ ", r"[\s\-]")
    return out


S = Skill
SKILLS: List[Skill] = [
    # Languages
    S("Python", "Languages"), S("Java", "Languages"), S("C++", "Languages", ("cpp",)),
    S("C", "Languages", pattern=r"C(?=\s*(?:[,/);\n]|\.(?!\w)|$|and\b|or\b|programming|language))", case_sensitive=True),
    S("C#", "Languages", ("csharp", "c sharp")), S("JavaScript", "Languages", ("JS", "ES6", "ECMAScript")),
    S("TypeScript", "Languages", ("TS",), implies=("JavaScript",)),
    S("Go", "Languages", pattern=r"Golang|Go(?=\s*(?:[,/);\n]|\.(?!\w)|$|and\b|or\b|programming|language))", case_sensitive=True),
    S("Rust", "Languages"), S("Kotlin", "Languages"), S("Swift", "Languages", case_sensitive=True),
    S("Ruby", "Languages"), S("PHP", "Languages"), S("Scala", "Languages"),
    S("R", "Languages", pattern=r"RStudio|R(?=\s*(?:[,/);\n]|\.(?!\w)|$|and\b|or\b|programming|language|\(|studio))", case_sensitive=True),
    S("MATLAB", "Languages"), S("SQL", "Languages"), S("Bash", "Languages", ("shell scripting", "zsh")),
    S("HTML", "Languages", ("HTML5",)), S("CSS", "Languages", ("CSS3", "Sass", "SCSS")),
    S("Objective-C", "Languages"), S("Dart", "Languages"), S("Haskell", "Languages"), S("OCaml", "Languages"),
    S("Julia", "Languages", case_sensitive=True), S("Verilog", "Languages", ("SystemVerilog",)), S("VHDL", "Languages"),
    S("Assembly", "Languages", ("x86", "ARM assembly", "MIPS")), S("Perl", "Languages"), S("Lua", "Languages"),
    S("Elixir", "Languages"), S("Solidity", "Languages"),
    # Frameworks and libraries
    S("React", "Frameworks", ("React.js", "ReactJS"), implies=("JavaScript",)),
    S("React Native", "Frameworks", implies=("React", "JavaScript")),
    S("Angular", "Frameworks", ("AngularJS",), implies=("JavaScript",)),
    S("Vue", "Frameworks", ("Vue.js", "VueJS"), implies=("JavaScript",)),
    S("Svelte", "Frameworks", implies=("JavaScript",)),
    S("Next.js", "Frameworks", ("NextJS",), implies=("React", "JavaScript")),
    S("Node.js", "Frameworks", ("NodeJS",), implies=("JavaScript",)),
    S("Express", "Frameworks", ("Express.js", "ExpressJS"), implies=("Node.js", "JavaScript"), pattern=r"Express(?:\.?\s?js|(?=\s*(?:[,/).;]|and\b|or\b|server|framework)))", case_sensitive=True),
    S("Django", "Frameworks", implies=("Python",)), S("Flask", "Frameworks", implies=("Python",)),
    S("FastAPI", "Frameworks", implies=("Python",)),
    S("Spring Boot", "Frameworks", ("Spring Framework", "Spring MVC"), implies=("Java",)),
    S(".NET", "Frameworks", ("dotnet", "ASP.NET", ".NET Core")),
    S("Ruby on Rails", "Frameworks", ("Rails",), implies=("Ruby",)),
    S("Flutter", "Frameworks", implies=("Dart",)), S("SwiftUI", "Frameworks", implies=("Swift",)),
    S("Tailwind", "Frameworks", ("TailwindCSS", "Tailwind CSS"), implies=("CSS",)),
    S("GraphQL", "Frameworks"), S("REST APIs", "Frameworks", ("REST", "RESTful", "REST API", "RESTful APIs")),
    S("gRPC", "Frameworks"), S("Qt", "Frameworks", case_sensitive=True),
    # Data, ML, AI
    S("Pandas", "Data & ML", implies=("Python",)), S("NumPy", "Data & ML", implies=("Python",)),
    S("scikit-learn", "Data & ML", ("sklearn", "scikit learn"), implies=("Python", "Machine Learning")),
    S("TensorFlow", "Data & ML", implies=("Machine Learning", "Deep Learning")),
    S("PyTorch", "Data & ML", implies=("Python", "Machine Learning", "Deep Learning")),
    S("Keras", "Data & ML", implies=("Machine Learning", "Deep Learning")),
    S("Hugging Face", "Data & ML", ("HuggingFace", "Transformers library"), implies=("Machine Learning",)),
    S("Spark", "Data & ML", ("Apache Spark", "PySpark"), case_sensitive=True),
    S("Hadoop", "Data & ML"), S("Kafka", "Data & ML", ("Apache Kafka",)), S("Airflow", "Data & ML"),
    S("dbt", "Data & ML", case_sensitive=True), S("Tableau", "Data & ML"), S("Power BI", "Data & ML", ("PowerBI",)),
    S("Excel", "Data & ML", pattern=r"Microsoft Excel|MS Excel|Excel(?!\s+(?:at|in)\b)", case_sensitive=True),
    S("Jupyter", "Data & ML", ("Jupyter Notebook",)), S("OpenCV", "Data & ML", implies=("Computer Vision",)),
    S("Machine Learning", "Data & ML", ("ML",)), S("Deep Learning", "Data & ML", ("neural networks", "neural network")),
    S("NLP", "Data & ML", ("natural language processing",)), S("Computer Vision", "Data & ML"),
    S("LLMs", "Data & ML", ("LLM", "large language models", "large language model", "generative AI", "GenAI")),
    S("Statistics", "Data & ML", ("statistical analysis", "statistical modeling")),
    S("Data Analysis", "Data & ML", ("data analytics", "analyzing data")),
    S("Data Visualization", "Data & ML", ("data viz",)), S("ETL", "Data & ML", ("data pipelines", "data pipeline")),
    S("A/B Testing", "Data & ML", ("A/B tests", "AB testing")),
    # Databases
    S("PostgreSQL", "Databases", ("Postgres",), implies=("SQL",)), S("MySQL", "Databases", implies=("SQL",)),
    S("SQLite", "Databases", implies=("SQL",)), S("MongoDB", "Databases", ("Mongo",)), S("Redis", "Databases"),
    S("DynamoDB", "Databases"), S("Cassandra", "Databases"), S("Elasticsearch", "Databases"),
    S("Snowflake", "Databases", implies=("SQL",)), S("BigQuery", "Databases", implies=("SQL",)),
    S("Firebase", "Databases"), S("Supabase", "Databases"),
    # Cloud and DevOps
    S("AWS", "Cloud & DevOps", ("Amazon Web Services", "EC2", "S3", "AWS Lambda")),
    S("GCP", "Cloud & DevOps", ("Google Cloud", "Google Cloud Platform")),
    S("Azure", "Cloud & DevOps", ("Microsoft Azure",)), S("Docker", "Cloud & DevOps", ("containerization",)),
    S("Kubernetes", "Cloud & DevOps", ("k8s",)), S("Terraform", "Cloud & DevOps"),
    S("CI/CD", "Cloud & DevOps", ("continuous integration", "CI / CD", "CICD")),
    S("GitHub Actions", "Cloud & DevOps", implies=("CI/CD",)), S("Jenkins", "Cloud & DevOps", implies=("CI/CD",)),
    S("Linux", "Cloud & DevOps", ("Unix",)), S("Git", "Cloud & DevOps", ("GitHub", "GitLab", "version control")),
    # Computer science
    S("Data Structures", "CS fundamentals", ("data structures and algorithms", "DSA")),
    S("Algorithms", "CS fundamentals", ("algorithm design",)),
    S("Object-Oriented Programming", "CS fundamentals", ("OOP", "object oriented programming", "object-oriented design")),
    S("Distributed Systems", "CS fundamentals"), S("Operating Systems", "CS fundamentals"),
    S("Networking", "CS fundamentals", ("computer networks", "TCP/IP")),
    S("Computer Architecture", "CS fundamentals"), S("Embedded Systems", "CS fundamentals", ("embedded software", "firmware")),
    S("Microservices", "CS fundamentals"), S("System Design", "CS fundamentals", ("systems design",)),
    S("Concurrency", "CS fundamentals", ("multithreading", "multi-threading", "parallel programming")),
    S("Unit Testing", "CS fundamentals", ("unit tests", "test-driven development", "TDD", "automated testing")),
    S("Cybersecurity", "CS fundamentals", ("information security", "network security", "penetration testing")),
    S("Compilers", "CS fundamentals"), S("Agile", "CS fundamentals", ("Scrum", "agile development")),
    # Tools and other fields
    S("Figma", "Tools"), S("Jira", "Tools"), S("Postman", "Tools"), S("Selenium", "Tools"), S("Jest", "Tools"),
    S("Pytest", "Tools", implies=("Python", "Unit Testing")), S("Cypress", "Tools"),
    S("Unity", "Tools", case_sensitive=True), S("Unreal Engine", "Tools", ("Unreal",)),
    S("ROS", "Tools", ("Robot Operating System",), case_sensitive=True), S("Arduino", "Tools"),
    S("Raspberry Pi", "Tools"), S("FPGA", "Tools"), S("CUDA", "Tools"), S("LabVIEW", "Tools"),
    S("SolidWorks", "Tools"), S("AutoCAD", "Tools"),
    S("Financial Modeling", "Business", ("financial models", "DCF", "LBO")), S("Accounting", "Business"),
    S("Product Management", "Business", ("product roadmap", "PRD", "PRDs")),
    S("Market Research", "Business"), S("UX Research", "Business", ("user research", "usability testing")),
]

BY_NAME: Dict[str, Skill] = {s.name.lower(): s for s in SKILLS}
_ALIAS: Dict[str, Skill] = {}
for _s in SKILLS:
    for _w in (_s.name, *_s.aliases):
        _ALIAS.setdefault(_w.lower(), _s)

# Phrases a posting asks for that a resume can't show by keyword and that
# everyone claims anyway. Left out of skill matching entirely.
SOFT_SKILLS = re.compile(
    r"communicat|teamwork|team player|collaborat|leadership|problem[- ]solv|attention to detail|self[- ]starter|"
    r"passion|curious|curiosity|motivated|fast[- ]paced|interpersonal|written|verbal|work ethic|ownership|"
    r"independent|organized|detail[- ]oriented|eager|willing|ability to learn|growth mindset|critical thinking",
    re.IGNORECASE,
)


def find_skills(text: str) -> List[str]:
    """Known skills mentioned in ``text``, in order of first mention."""
    if not text:
        return []
    found: List[Tuple[int, str]] = []
    for skill in SKILLS:
        m = skill.regex.search(text)
        if m:
            found.append((m.start(), skill.name))
    found.sort()
    return [name for _, name in found]


def with_implied(names: Iterable[str]) -> Set[str]:
    """Skills plus the ones they imply (Django -> Python), canonical names."""
    out: Set[str] = set()
    stack = [canonical(n) for n in names]
    while stack:
        name = stack.pop()
        if name in out:
            continue
        out.add(name)
        skill = BY_NAME.get(name.lower())
        if skill:
            stack.extend(skill.implies)
    return out


def canonical(name: str) -> str:
    """The dictionary's spelling of a skill ("reactjs" -> "React"), or the
    cleaned-up phrase when it isn't in the dictionary."""
    clean = re.sub(r"\s+", " ", name).strip().strip(".,;:").strip()
    skill = _ALIAS.get(clean.lower())
    if skill:
        return skill.name
    best: Optional[Tuple[int, str]] = None
    for skill in SKILLS:
        m = skill.regex.search(clean)
        if m and (best is None or len(m[0]) > best[0]):
            best = (len(m[0]), skill.name)
    if best and best[0] >= 0.6 * len(clean):
        return best[1]
    return clean


def group_of(name: str) -> str:
    skill = BY_NAME.get(name.lower())
    return skill.group if skill else "Other"


def normalize_requested(phrases: Sequence[str]) -> List[str]:
    """Turn a posting's skill phrases ("Experience with React or Vue") into
    skill names: known skills inside each phrase, or the phrase itself when it
    names something outside the dictionary. Soft skills are dropped."""
    out: List[str] = []
    for phrase in phrases:
        phrase = str(phrase).strip()
        if not phrase or SOFT_SKILLS.search(phrase):
            continue
        known = find_skills(phrase)
        if known:
            out.extend(known)
        elif len(phrase) <= 40:
            out.append(canonical(phrase))
    seen: Set[str] = set()
    unique = []
    for name in out:
        if name.lower() not in seen:
            seen.add(name.lower())
            unique.append(name)
    return unique


def mentioned_in(name: str, text: str) -> bool:
    """Whether ``text`` mentions skill ``name`` (dictionary pattern if known,
    else a whole-phrase match)."""
    skill = BY_NAME.get(name.lower())
    if skill:
        return bool(skill.regex.search(text))
    return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text, re.IGNORECASE))


def has_skill(name: str, profile_skills: Iterable[str], resume_text: str = "") -> bool:
    """Whether you have ``name``: listed in your profile (directly or implied),
    or mentioned anywhere in your resume."""
    have = {s.lower() for s in with_implied(profile_skills)}
    if canonical(name).lower() in have:
        return True
    return bool(resume_text) and mentioned_in(canonical(name), resume_text)
