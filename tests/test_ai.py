"""The local-AI paths, run against a fake Ollama server (tests/fake_ollama.py)."""

import os
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from showcase import ai
from showcase.api import app

from .fake_ollama import FakeOllama
from .support import CSV, JOB, RESUME


class ClientTest(unittest.TestCase):
    def setUp(self):
        ai.forget_status()

    def test_normalize_url(self):
        self.assertEqual(ai.normalize_url("100.1.2.3"), "http://100.1.2.3:11434")
        self.assertEqual(ai.normalize_url("http://pc:8080/"), "http://pc:8080")
        with self.assertRaises(ValueError):
            ai.normalize_url("ftp://pc")

    def test_structured_request_shape(self):
        with FakeOllama() as fake:
            answer = ai.OllamaClient(fake.url).structured("qwen3:14b", "system", "user", {"type": "object"})
        self.assertEqual(answer["headline"], "I reached an offer this season.")
        sent = fake.requests[0]
        self.assertEqual(sent["format"], {"type": "object"})
        self.assertIs(sent["think"], False)
        self.assertIs(sent["stream"], False)
        self.assertEqual(sent["options"]["num_ctx"], 8192)

    def test_retries_without_think_for_older_models(self):
        with FakeOllama(reject_think=True) as fake:
            ai.OllamaClient(fake.url).structured("llama3", "s", "u", {"type": "object"})
        self.assertIn("think", fake.requests[0])
        self.assertNotIn("think", fake.requests[1])

    def test_bad_answers_raise(self):
        with FakeOllama(reply=lambda body: "not json at all") as fake:
            with self.assertRaises(ai.AIError):
                ai.OllamaClient(fake.url).structured("m", "s", "u", {})
        with FakeOllama(reply=lambda body: [1, 2]) as fake:
            with self.assertRaises(ai.AIError):
                ai.OllamaClient(fake.url).structured("m", "s", "u", {})

    def test_unreachable(self):
        with self.assertRaises(ai.AIUnavailable):
            ai.OllamaClient("http://pc.invalid:11434").models()

    def test_unreachable_says_where_it_looked(self):
        ai.forget_status()
        with self.assertRaises(ai.AIUnavailable) as other:
            ai.connect("http://gpu-box.invalid:11434", "", False)
        self.assertIn("can't reach Ollama at gpu-box.invalid.", str(other.exception))
        ai.forget_status()
        with mock.patch.object(ai, "LOCAL_URL", "http://127.0.0.1:9"), self.assertRaises(ai.AIUnavailable) as both:
            ai.connect("http://gpu-box.invalid:11434", "", True)
        self.assertIn("at gpu-box.invalid or on this computer", str(both.exception))
        ai.forget_status()
        with self.assertRaises(ai.AIUnavailable) as here:
            ai.connect("http://127.0.0.1:9", "", True)
        self.assertIn("can't reach Ollama on this computer.", str(here.exception))
        ai.forget_status()

    def test_connect_prefers_configured_model(self):
        with FakeOllama(models=["llama3:latest", "qwen3:14b", "nomic-embed-text"]) as fake:
            conn = ai.connect(fake.url, "qwen3:14b", False)
            self.assertEqual(conn.model, "qwen3:14b")
            ai.forget_status()
            conn = ai.connect(fake.url, "not-installed", False)
            self.assertEqual(conn.model, "llama3:latest")       # first installed, embeddings skipped
            self.assertFalse(conn.fallback)

    def test_falls_back_to_this_computer_when_pc_is_off(self):
        with FakeOllama() as local, mock.patch.object(ai, "LOCAL_URL", local.url):
            conn = ai.connect("http://pc.invalid:11434", "", True)
            self.assertTrue(conn.fallback)
            self.assertEqual(conn.url, local.url)
            ai.forget_status()
            with self.assertRaises(ai.AIUnavailable):
                ai.connect("http://pc.invalid:11434", "", False)

    def test_no_models_installed(self):
        with FakeOllama(models=[]) as fake:
            with self.assertRaises(ai.AIUnavailable) as caught:
                ai.connect(fake.url, "", False)
        self.assertIn("ollama pull", str(caught.exception))

    def test_status_is_cached_briefly(self):
        with FakeOllama() as fake:
            ai.connect(fake.url, "", False)
        # The server is gone, but the cached answer is still used...
        self.assertEqual(ai.connect(fake.url, "", False).url, fake.url)
        # ...until a fresh check is asked for.
        with self.assertRaises(ai.AIUnavailable):
            ai.connect(fake.url, "", False, fresh=True)

    def test_number_check(self):
        facts = "Fit score 75 out of 100. You show 3 of 4 required skills. 1,200 users."
        self.assertEqual(ai.unverified_numbers("Score 75, with 1200 users", facts), [])
        self.assertEqual(ai.unverified_numbers("You have 7 internships", facts), ["7"])
        self.assertEqual(ai.checked(["3 of 4 skills", "8 offers"], facts), ["3 of 4 skills"])
        self.assertEqual(ai.items(["- one\n- two", " three "], 2), ["one", "two"])

    def test_long_answers_are_cut_to_length(self):
        text = "One. Two! Three? Four. Five. Six."
        self.assertEqual(ai.first_sentences(text, 4), "One. Two! Three? Four.")
        self.assertEqual(ai.first_sentences("No period at all", 4), "No period at all")


class ApiWithAITest(unittest.TestCase):
    """The API's AI features end to end, with the fake server as the configured Ollama."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        os.environ["SHOWCASE_DB"] = os.path.join(self.dir.name, "test.db")
        ai.forget_status()
        self.fake = FakeOllama().__enter__()
        self.client = TestClient(app)
        self.client.put("/api/settings", json={"ai_url": self.fake.url, "ai_fallback": False})

    def tearDown(self):
        self.fake.__exit__(None, None, None)
        os.environ.pop("SHOWCASE_DB", None)
        self.dir.cleanup()

    def test_status(self):
        status = self.client.get("/api/ai/status").json()
        self.assertTrue(status["on"])
        self.assertEqual(status["model"], "qwen3:14b")

    def test_resume_reading_checks_the_ai(self):
        up = self.client.post("/api/resume?filename=resume.txt", content=RESUME.encode()).json()
        self.assertEqual(up["resume"]["parsed_by"], "qwen3:14b")
        profile = up["profile"]
        self.assertNotIn("Rust", profile["skills"])
        self.assertIn("FastAPI", profile["skills"])
        self.assertEqual([e["organization"] for e in profile["experiences"]],
                         ["Acme Logistics", "State Tech Robotics Lab"])
        self.assertEqual(profile["internships"], 1)
        self.assertEqual(profile["other_roles"], 1)
        self.assertEqual(profile["highlights"], ["Cut nightly report runtime by 35% by rewriting SQL queries"])
        self.assertIsNone(up["note"])

    def test_odds_with_ai(self):
        self.client.post("/api/resume?filename=resume.txt", content=RESUME.encode())
        check = self.client.post("/api/odds", json={"job_text": JOB}).json()
        req = check["requirements"]
        self.assertEqual(check["model"], "qwen3:14b")
        self.assertEqual(check["company"], "Globex Corporation")
        self.assertNotIn("Haskell", req["required_skills"])
        self.assertNotIn("communication", [s.lower() for s in req["preferred_skills"]])
        self.assertEqual(req["majors"], ["Computer Science"])            # "related field" filtered out
        self.assertEqual(req["sponsorship"], "not_available")
        # The posting is sent fenced off as untrusted text.
        self.assertIn("<<<", self.fake.requests[-1]["messages"][1]["content"])

        done = self.client.post(f"/api/odds/{check['id']}/summary").json()["summary"]
        self.assertEqual(done["by"], "qwen3:14b")
        self.assertEqual(done["strengths"], ["You show 3 of the 4 required skills."])   # invented "7" dropped
        self.assertTrue(done["next_steps"])

    def test_ai_failure_falls_back_to_rules(self):
        self.client.post("/api/resume?filename=resume.txt&use_ai=false", content=RESUME.encode())
        self.fake.reply = lambda body: "garbage"
        check = self.client.post("/api/odds", json={"job_text": JOB}).json()
        self.assertEqual(check["model"], "rules")
        self.assertIn("couldn't read", check["note"])
        summary = self.client.post(f"/api/odds/{check['id']}/summary").json()["summary"]
        self.assertEqual(summary["by"], "rules")
        self.assertIn("AI:", summary["note"])

    def test_brag_sheet(self):
        self.assertEqual(self.client.post("/api/brag").status_code, 400)   # nothing to brag about yet
        preview = self.client.post("/api/import/preview", json={"text": CSV}).json()
        self.client.post("/api/import/commit", json={"text": CSV, "mapping": preview["mapping"]})
        brag = self.client.post("/api/brag").json()
        self.assertEqual(brag["wins"], ["Offer from Stark Industries"])    # "40 companies" dropped
        self.assertFalse(brag["stale"])
        self.assertFalse(self.client.get("/api/overview").json()["brag"]["stale"])
        # New activity makes the saved brag sheet out of date.
        self.client.post("/api/applications", json={"company": "New Co", "role": "SWE Intern"})
        self.assertTrue(self.client.get("/api/overview").json()["brag"]["stale"])


if __name__ == "__main__":
    unittest.main()
