"""Shared test data: a made-up student's resume, a job posting, and a CSV like
Simplify's export. None of it is real."""

from fastapi.testclient import TestClient


def local_client(app):
    """A test client at the app's real address: requests for any other are refused."""
    return TestClient(app, base_url="http://127.0.0.1:8100")


RESUME = """\
Jordan Avery
jordan.avery@example.edu | github.com/javery

EDUCATION
State Tech University                                   Expected May 2027
B.S. in Computer Science, GPA: 3.62/4.0
Relevant Coursework: Data Structures, Algorithms, Operating Systems

EXPERIENCE
Software Engineering Intern, Acme Logistics                     Jun 2025 – Aug 2025
• Built a shipment-tracking API in Python and FastAPI used by 40 warehouse staff
• Cut nightly report runtime by 35% by rewriting SQL queries in PostgreSQL
Undergraduate Research Assistant, State Tech Robotics Lab       Sep 2024 – Present
• Trained PyTorch models for object detection, improving accuracy 12%

PROJECTS
Campus Eats (React, Node.js, MongoDB)
• Food-truck finder used by 1,200 students in its first month
Budget Bot (Python, Docker)
• Discord bot that tracks shared expenses

SKILLS
Languages: Python, Java, JavaScript, SQL, C++
Tools: React, Node.js, Docker, Git, Linux, AWS
"""

JOB = """\
Software Engineering Intern - Summer 2026
Globex Corporation

About the role
You'll build backend services that power our logistics platform.

Minimum qualifications
- Pursuing a Bachelor's or Master's degree in Computer Science or a related field
- Graduating between December 2026 and June 2027
- Experience with Python or Java
- Familiarity with SQL and REST APIs
- Minimum 3.0 GPA

Preferred qualifications
- Experience with Kubernetes and Go
- Exposure to AWS
- Strong communication skills

Globex will not sponsor work visas for this position.
"""

CSV = """\
Company,Position Title,Status,Date Applied,Last Updated,Location,Job Link
Globex,Software Engineering Intern,Interviewing,2026-09-01,2026-09-20,Remote,https://example.com/1
Initech,Backend Intern,Applied,2026-09-03,,Austin TX,
Umbrella,Data Analyst Intern,Rejected,2026-08-20,2026-09-10,,
Hooli,SWE Intern,Online Assessment,2026-10-01,,,
Stark Industries,ML Intern,Offer,2026-08-01,2026-10-15,,
Wayne Enterprises,Quant Intern,Saved,,,,
,Missing Company Intern,Applied,2026-09-01,,,
"""
