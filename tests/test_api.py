import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from showcase import ai
from showcase.api import app

from .support import CSV, JOB, RESUME


class ApiTest(unittest.TestCase):
    """The web API end to end, with the AI switched off."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        os.environ["SHOWCASE_DB"] = os.path.join(self.dir.name, "test.db")
        ai.forget_status()
        self.client = TestClient(app)
        r = self.client.put("/api/settings", json={"ai_url": "", "ai_fallback": False})
        self.assertEqual(r.status_code, 200)

    def tearDown(self):
        os.environ.pop("SHOWCASE_DB", None)
        self.dir.cleanup()

    def test_ai_off_is_reported(self):
        status = self.client.get("/api/ai/status").json()
        self.assertFalse(status["on"])

    def test_settings_show_where_the_data_is(self):
        self.assertEqual(self.client.get("/api/settings").json()["data_file"], os.environ["SHOWCASE_DB"])

    def test_applications_flow(self):
        c = self.client
        created = c.post("/api/applications", json={"company": "Globex", "role": "SWE Intern",
                                                    "applied_on": "2026-09-01"}).json()
        self.assertEqual(created["status"], "applied")
        self.assertEqual(created["ghost"]["kind"], "ghosted")  # silent since September
        moved = c.post(f"/api/applications/{created['id']}/status", json={"status": "interview"}).json()
        self.assertEqual(moved["furthest"], "interview")
        self.assertIsNone(moved["ghost"])
        self.assertEqual(c.post("/api/applications", json={"company": "X", "role": "Y", "applied_on": "2099-01-01"})
                         .status_code, 400)
        overview = c.get("/api/overview").json()
        self.assertEqual(overview["counts"]["interview"], 1)
        self.assertEqual(c.delete(f"/api/applications/{created['id']}").json(), {"ok": True})
        self.assertEqual(c.get("/api/applications").json(), [])

    def test_deadline_is_saved_checked_and_cleared(self):
        c = self.client
        app_id = c.post("/api/applications", json={"company": "Globex", "role": "SWE Intern"}).json()["id"]
        url = f"/api/applications/{app_id}"
        self.assertIsNone(c.get(url).json()["due_at"])
        self.assertEqual(c.patch(url, json={"due_at": "2099-10-02T17:00"}).json()["due_at"], "2099-10-02T17:00")
        self.assertEqual(c.patch(url, json={"due_at": "2099-10-02"}).json()["due_at"], "2099-10-02")
        self.assertEqual(c.patch(url, json={"due_at": "next Friday"}).status_code, 400)
        # Editing something else leaves it alone.
        self.assertEqual(c.patch(url, json={"notes": "hi"}).json()["due_at"], "2099-10-02")
        self.assertIsNone(c.patch(url, json={"due_at": None}).json()["due_at"])

    def test_status_change_keeps_a_coming_deadline_and_drops_a_past_one(self):
        c = self.client
        app_id = c.post("/api/applications", json={"company": "Globex", "role": "SWE Intern"}).json()["id"]
        url = f"/api/applications/{app_id}"
        c.patch(url, json={"due_at": "2099-10-02"})
        self.assertEqual(c.post(f"{url}/status", json={"status": "oa"}).json()["due_at"], "2099-10-02")
        c.patch(url, json={"due_at": "2020-01-01"})
        self.assertIsNone(c.post(f"{url}/status", json={"status": "interview"}).json()["due_at"])

    def test_undo_puts_a_status_change_back_exactly(self):
        c = self.client
        for start in ("saved", "applied", "interview"):
            app_id = c.post("/api/applications", json={"company": "Globex", "role": start, "status": start}).json()["id"]
            url = f"/api/applications/{app_id}"
            c.post(f"{url}/snooze?days=10")
            before = c.patch(url, json={"due_at": "2020-01-01"}).json()
            self.assertEqual(c.post(f"{url}/status", json={"status": "rejected"}).json()["status"], "rejected")
            c.post(f"{url}/restore", json={
                **{k: before[k] for k in ("status", "applied_on", "due_at", "snoozed_until")},
                "event_ids": [e["id"] for e in before["events"]]})
            after = c.get(url).json()
            before.pop("updated_at"), after.pop("updated_at")
            self.assertEqual(after, before)
        self.assertEqual(c.post(f"{url}/restore", json={"status": "nope", "event_ids": []}).status_code, 400)

    def test_import_then_ghosts(self):
        c = self.client
        preview = c.post("/api/import/preview", json={"text": CSV}).json()
        result = c.post("/api/import/commit", json={"text": CSV, "mapping": preview["mapping"]}).json()
        self.assertEqual(result["added"], 6)
        ghosts = c.get("/api/ghosts").json()
        initech = [g for g in ghosts["ghosted"] if g["company"] == "Initech"]
        self.assertEqual(len(initech), 1)
        marked = c.post("/api/ghosts/confirm", json={"ids": [initech[0]["id"]]}).json()
        self.assertEqual(marked["marked"], 1)
        self.assertEqual(c.get("/api/ghosts").json()["confirmed"], 1)

    def test_resume_and_odds(self):
        c = self.client
        self.assertEqual(c.post("/api/odds", json={"job_text": JOB}).status_code, 400)  # no resume yet
        up = c.post("/api/resume?filename=resume.txt&use_ai=false", content=RESUME.encode()).json()
        self.assertEqual(up["profile"]["school"], "State Tech University")
        profile = {**up["profile"], "needs_sponsorship": True}
        profile = {k: profile[k] for k in ("name", "school", "degree", "major", "grad_month", "gpa", "skills",
                                           "internships", "projects", "highlights", "needs_sponsorship")}
        self.assertEqual(c.put("/api/profile", json=profile).status_code, 200)

        check = c.post("/api/odds", json={"job_text": JOB, "company": "Globex", "use_ai": False}).json()
        self.assertEqual(check["result"]["band"], "long_shot")       # needs sponsorship; posting won't
        rescored = c.post(f"/api/odds/{check['id']}/rescore",
                          json={"required_skills": ["Python", "SQL"]}).json()
        self.assertEqual([s["name"] for s in rescored["result"]["skills"]["required"]], ["Python", "SQL"])
        summary = c.post(f"/api/odds/{check['id']}/summary?use_ai=false").json()["summary"]
        self.assertEqual(summary["by"], "rules")
        self.assertIn("long shot", summary["headline"].lower())
        self.assertEqual(len(c.get("/api/odds").json()), 1)

    def test_bad_resume(self):
        r = self.client.post("/api/resume?filename=photo.png", content=b"\x89PNG" + b"0" * 500)
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
