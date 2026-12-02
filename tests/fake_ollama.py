"""A stand-in Ollama server for tests, so the AI paths run without a model.

It answers /api/tags with one model and /api/chat with a scripted JSON reply
chosen by which job the request is for (read a resume, read a posting, write
a verdict, write a brag sheet). Chat requests with "stream": true get their
answer back a few words at a time, like Ollama sends it. Every request is
recorded for assertions.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional

RESUME_REPLY = {
    "name": "Jordan Avery", "school": "State Tech University", "degree": "B.S.", "major": "Computer Science",
    "graduation": "May 2027", "gpa": 3.62,
    # "Rust" isn't in the resume: the app must drop it.
    "skills": ["Python", "FastAPI", "PostgreSQL", "Rust"],
    "experiences": [
        {"title": "Software Engineering Intern", "organization": "Acme Logistics", "dates": "Jun 2025 – Aug 2025",
         "is_internship": True},
        {"title": "Undergraduate Research Assistant", "organization": "State Tech Robotics Lab",
         "dates": "Sep 2024 – Present", "is_internship": False},
        # Not in the resume: dropped.
        {"title": "Intern", "organization": "Made Up Corp", "dates": "2024", "is_internship": True},
    ],
    "projects": [{"name": "Campus Eats", "technologies": ["React", "Node.js", "MongoDB"]}],
    # The second highlight invents a number: dropped.
    "highlights": ["Cut nightly report runtime by 35% by rewriting SQL queries", "Grew signups 900%"],
}

JOB_REPLY = {
    "company": "Globex Corporation", "role": "Software Engineering Intern",
    "required_skills": ["Python", "Java", "SQL", "REST APIs", "Haskell"],   # Haskell isn't in the posting
    "preferred_skills": ["Kubernetes", "Go", "AWS", "communication"],
    "min_gpa": 3.0, "graduation_earliest": "December 2026", "graduation_latest": "June 2027",
    "degree_levels": ["bachelor", "master"], "majors": ["Computer Science", "related field"],
    "sponsorship": "not_available", "min_years_experience": None,
}

VERDICT_REPLY = {
    "headline": "You're a strong shot here because you show most required skills.",
    "strengths": ["You show 3 of the 4 required skills.", "You have 7 internships."],   # 7 is invented
    "gaps": ["REST APIs isn't on your resume."],
    "next_steps": ["Add the API you built at Acme to your resume as a REST API."],
}

BRAG_REPLY = {
    "headline": "I reached an offer this season.",
    "summary": "I applied to 5 companies and got an offer from Stark Industries.",
    "wins": ["Offer from Stark Industries", "Interviewed at 40 companies"],   # 40 is invented
}


FAIL_AFTER = "<<fail>>"   # in a streamed answer: stop here and send this error instead

CHAT_REPLY = "**Follow up with Zillow** this week. You have 45 days left."   # 45 isn't in the facts


def default_reply(body: Dict[str, Any]) -> Dict[str, Any]:
    system = body["messages"][0]["content"]
    if body.get("stream"):
        return CHAT_REPLY
    if "resume" in system and "form" in system:
        return RESUME_REPLY
    if "job posting" in system:
        return JOB_REPLY
    if "career advisor" in system:
        return VERDICT_REPLY
    return BRAG_REPLY


class FakeOllama:
    def __init__(self, models: Optional[List[str]] = None,
                 reply: Callable[[Dict[str, Any]], Any] = default_reply, reject_think: bool = False) -> None:
        self.models = models if models is not None else ["qwen3:14b"]
        self.reply = reply
        self.reject_think = reject_think
        self.requests: List[Dict[str, Any]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def _send(self, status: int, payload: Any) -> None:
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                if self.path == "/api/tags":
                    self._send(200, {"models": [{"name": m} for m in fake.models]})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(body)
                if fake.reject_think and "think" in body:
                    self._send(400, {"error": "model does not support think"})
                    return
                answer = fake.reply(body)
                content = answer if isinstance(answer, str) else json.dumps(answer)
                if body.get("stream"):
                    self._stream(content)
                else:
                    self._send(200, {"message": {"role": "assistant", "content": content}})

            def _stream(self, content: str) -> None:
                """Send the answer as Ollama does: a JSON line per piece, then
                a final line with done: true. FAIL_AFTER in the answer makes
                it break off with an error at that point instead."""
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                text, _, failure = content.partition(FAIL_AFTER)
                words = text.split(" ")
                for i, word in enumerate(words):
                    piece = word + (" " if i < len(words) - 1 else "")
                    line = {"message": {"role": "assistant", "content": piece}, "done": False}
                    self.wfile.write((json.dumps(line) + "\n").encode())
                    self.wfile.flush()
                if failure:
                    self.wfile.write((json.dumps({"error": failure}) + "\n").encode())
                    return
                self.wfile.write((json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}) + "\n").encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "FakeOllama":
        self.thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.server.shutdown()
        self.server.server_close()
