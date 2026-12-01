"""How the pieces behave in the cases last session's tests didn't reach:
PDF resumes, editing history, messier CSVs, the ghost and timing rules, and
the parts of the odds verdict that depend on your profile."""

import os
import tempfile
import unittest
from datetime import date, timedelta

from fastapi.testclient import TestClient

from showcase import ai, importer, insights, odds, resume
from showcase.api import app
from showcase.store import Store

from .support import JOB, RESUME


def make_pdf(text: str) -> bytes:
    """A minimal one-page PDF with ``text`` in Helvetica, built by hand so the
    tests need no PDF-writing library."""
    lines = text.replace("•", "-").replace("–", "-").split("\n")

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream = "BT /F1 10 Tf 12 TL 40 780 Td " + " ".join(f"({esc(l)}) '" for l in lines) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


class PdfResumeTest(unittest.TestCase):
    def test_reads_a_pdf_resume(self):
        text = resume.extract_text("Resume.PDF", make_pdf(RESUME))
        self.assertIn("State Tech University", text)
        parsed = resume.read_rules(text)
        self.assertEqual(parsed["school"], "State Tech University")
        self.assertEqual(parsed["gpa"], 3.62)
        self.assertEqual(parsed["grad_month"], "2027-05")
        self.assertIn("PyTorch", parsed["skills"])
        self.assertEqual(parsed["internships"], 1)

    def test_pdf_detected_by_content(self):
        # A PDF saved without the extension is still read as a PDF.
        self.assertIn("Jordan Avery", resume.extract_text("resume", make_pdf(RESUME)))

    def test_broken_pdf(self):
        with self.assertRaises(resume.ResumeError):
            resume.extract_text("resume.pdf", b"%PDF-1.4\n garbage " * 20)

    def test_too_big(self):
        with self.assertRaises(resume.ResumeError):
            resume.extract_text("resume.txt", b"a" * (resume.MAX_BYTES + 1))

    def test_new_resume_keeps_your_own_answers(self):
        previous = {"needs_sponsorship": True, "target_roles": ["SWE"], "school": "Old School"}
        profile = resume.profile_from(resume.read_rules(RESUME), previous)
        self.assertTrue(profile["needs_sponsorship"])
        self.assertEqual(profile["target_roles"], ["SWE"])
        self.assertEqual(profile["school"], "State Tech University")


class StoreHistoryTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def tearDown(self):
        self.store.close()

    def test_saved_then_applied(self):
        app_id = self.store.add_application({"company": "A", "role": "Intern", "status": "saved"})
        app = self.store.get_application(app_id)
        self.assertIsNone(app["applied_on"])
        self.assertEqual(app["events"], [])
        self.store.set_status(app_id, "applied", "2026-10-01")
        app = self.store.get_application(app_id)
        self.assertEqual(app["applied_on"], "2026-10-01")
        self.assertEqual([e["status"] for e in app["events"]], ["applied"])

    def test_jumping_straight_to_interview_records_the_application(self):
        app_id = self.store.add_application({"company": "A", "role": "Intern", "status": "saved"})
        self.store.set_status(app_id, "interview", "2026-10-05")
        app = self.store.get_application(app_id)
        self.assertEqual([e["status"] for e in app["events"]], ["applied", "interview"])

    def test_deleting_an_event_rolls_the_status_back(self):
        app_id = self.store.add_application({"company": "A", "role": "Intern", "applied_on": "2026-09-01"})
        self.store.set_status(app_id, "oa", "2026-09-10")
        self.store.set_status(app_id, "rejected", "2026-09-20")
        rejected = [e for e in self.store.get_application(app_id)["events"] if e["status"] == "rejected"][0]
        self.store.delete_event(app_id, rejected["id"])
        self.assertEqual(self.store.get_application(app_id)["status"], "oa")

    def test_editing_the_applied_date_moves_its_event(self):
        app_id = self.store.add_application({"company": "A", "role": "Intern", "applied_on": "2026-09-01"})
        self.store.update_application(app_id, {"applied_on": "2026-08-25"})
        app = self.store.get_application(app_id)
        self.assertEqual(app["events"][0]["on_date"], "2026-08-25")

    def test_status_is_not_set_through_update(self):
        app_id = self.store.add_application({"company": "A", "role": "Intern", "applied_on": "2026-09-01"})
        self.store.update_application(app_id, {"status": "offer"})
        self.assertEqual(self.store.get_application(app_id)["status"], "applied")

    def test_unknown_status(self):
        with self.assertRaises(ValueError):
            self.store.add_application({"company": "A", "role": "B", "status": "hired!"})

    def test_deleting_an_application_deletes_its_events_and_unlinks_checks(self):
        app_id = self.store.add_application({"company": "A", "role": "Intern", "applied_on": "2026-09-01"})
        check = self.store.add_analysis({"application_id": app_id, "company": "A", "role": "Intern", "job_text": "x",
                                         "requirements": {}, "result": {}, "model": "rules"})
        self.store.delete_application(app_id)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
        self.assertIsNone(self.store.get_analysis(check)["application_id"])


class MessyCsvTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.today = date(2026, 11, 30)

    def tearDown(self):
        self.store.close()

    def test_semicolons_bom_and_us_dates(self):
        text = "﻿Employer;Job Title;Stage;Application Date\nAcme;SWE Intern;Phone Screen;9/14/2026\n"
        preview = importer.preview(text)
        self.assertEqual(preview["headers"][0], "Employer")
        result = importer.commit(self.store, text, preview["mapping"], self.today)
        self.assertEqual(result["added"], 1)
        app = self.store.find_application("Acme", "SWE Intern")
        self.assertEqual((app["status"], app["applied_on"]), ("screen", "2026-09-14"))

    def test_unknown_status_words_are_reported_and_read_as_applied(self):
        text = "Company,Role,Status\nAcme,Intern,Thinking about it\n"
        preview = importer.preview(text)
        self.assertEqual(preview["statuses"][0]["understood"], False)
        self.assertEqual(preview["statuses"][0]["status"], "applied")

    def test_applying_again_next_season_is_a_new_application(self):
        mapping = {"company": 0, "role": 1, "status": 2, "applied_on": 3, "updated_on": None, "location": None,
                   "url": None, "notes": None}
        importer.commit(self.store, "C,R,S,D\nAcme,Intern,Rejected,2025-09-01\n", mapping, self.today)
        importer.commit(self.store, "C,R,S,D\nAcme,Intern,Applied,2026-09-01\n", mapping, self.today)
        self.assertEqual(len(self.store.list_applications()), 2)

    def test_closed_here_stays_closed(self):
        mapping = importer.guess_mapping(["Company", "Title", "Status"])
        importer.commit(self.store, "Company,Title,Status\nAcme,Intern,Applied\n", mapping, self.today)
        app = self.store.find_application("Acme", "Intern")
        self.store.set_status(app["id"], "ghosted")
        importer.commit(self.store, "Company,Title,Status\nAcme,Intern,Interviewing\n", mapping, self.today)
        self.assertEqual(self.store.find_application("Acme", "Intern")["status"], "ghosted")

    def test_empty_and_header_only(self):
        for text in ("", "Company,Role\n"):
            with self.assertRaises(ValueError):
                importer.preview(text)


class GhostRulesTest(unittest.TestCase):
    today = date(2026, 11, 30)

    def app(self, status="applied", applied_days_ago=40, events=(), **extra):
        applied = (self.today - timedelta(days=applied_days_ago)).isoformat()
        evs = [{"id": 1, "status": "applied", "on_date": applied, "estimated": False, "note": ""}]
        for i, (st, days_ago) in enumerate(events, start=2):
            evs.append({"id": i, "status": st, "on_date": (self.today - timedelta(days=days_ago)).isoformat(),
                        "estimated": False, "note": ""})
        return {"id": 1, "company": "A", "role": "Software Intern", "status": status, "applied_on": applied,
                "snoozed_until": None, "events": evs, **extra}

    def test_thresholds(self):
        self.assertIsNone(insights.ghost_state(self.app(applied_days_ago=10), self.today))
        self.assertEqual(insights.ghost_state(self.app(applied_days_ago=15), self.today)["kind"], "quiet")
        self.assertEqual(insights.ghost_state(self.app(applied_days_ago=30), self.today)["kind"], "ghosted")
        # Custom threshold from Settings.
        self.assertEqual(insights.ghost_state(self.app(applied_days_ago=30), self.today, ghost_days=45)["kind"],
                         "quiet")

    def test_silence_counts_from_the_last_news(self):
        app = self.app("interview", 60, [("interview", 25)])
        state = insights.ghost_state(app, self.today)
        self.assertEqual((state["kind"], state["days_silent"]), ("stalled", 25))
        self.assertEqual(insights.ghost_state(self.app("interview", 60, [("interview", 12)]), self.today)["kind"],
                         "quiet")

    def test_closed_and_saved_are_never_ghosts(self):
        for status in ("rejected", "offer", "withdrawn", "ghosted", "accepted"):
            self.assertIsNone(insights.ghost_state(self.app(status, 90), self.today), status)
        self.assertIsNone(insights.ghost_state({**self.app(), "status": "saved", "applied_on": None}, self.today))

    def test_timing_from_your_history(self):
        apps = [self.app("rejected", 60, [("rejected", 60 - d)]) for d in (3, 5, 8, 10, 12, 14, 20, 26, 33, 45)]
        timing = insights.response_timing(apps, 30)
        self.assertEqual(timing["samples"], 10)
        self.assertEqual(timing["median_days"], 13)
        self.assertEqual(timing["within_threshold_pct"], 80)
        self.assertEqual(timing["p90_days"], 33)

    def test_estimated_dates_are_left_out_of_timing(self):
        app = self.app("oa", 30, [("oa", 0)])
        app["events"][1]["estimated"] = True
        self.assertIsNone(insights.response_days(app))

    def test_role_families(self):
        cases = {"Software Engineer Intern": "Software engineering", "Quantitative Trader Intern": "Quant & trading",
                 "Machine Learning Intern": "ML & AI", "Data Analyst Intern": "Data",
                 "Embedded Firmware Intern": "Hardware & embedded", "Product Manager Intern": "Product & design",
                 "Investment Banking Summer Analyst": "Finance & business", "Barista": "Other"}
        for role, family in cases.items():
            self.assertEqual(insights.role_family(role), family, role)

    def test_weekly_buckets(self):
        apps = [self.app("rejected", 3, [("rejected", 1)]), self.app("oa", 4, [("oa", 2)]), self.app("applied", 5),
                self.app("applied", 400)]   # outside the 16 weeks shown
        weeks = insights.overview(apps, self.today)["weekly"]
        self.assertEqual(len(weeks), 16)
        self.assertEqual(sum(w["forward"] + w["rejected"] + w["no_answer"] for w in weeks), 3)
        self.assertEqual(weeks[-1]["week"], "2026-11-30")   # weeks start on Monday


class OddsBehaviorTest(unittest.TestCase):
    def setUp(self):
        self.profile = {**resume.profile_from(resume.read_rules(RESUME), {}), "needs_sponsorship": False}
        self.req = odds.read_rules(JOB)

    def test_more_skills_mean_a_higher_score(self):
        base = odds.score(self.profile, self.req, "", "typical")["score"]
        more = odds.score({**self.profile, "skills": self.profile["skills"] + ["REST APIs", "Kubernetes"]},
                          self.req, "", "typical")["score"]
        self.assertGreater(more, base)

    def test_missing_gpa_is_unclear_not_failed(self):
        result = odds.score({**self.profile, "gpa": None}, self.req, "", "typical")
        gpa = [g for g in result["gates"] if g["key"] == "gpa"][0]
        self.assertEqual(gpa["status"], "unknown")
        self.assertNotEqual(result["band"], "long_shot")

    def test_low_gpa_fails(self):
        result = odds.score({**self.profile, "gpa": 2.8}, self.req, "", "typical")
        self.assertEqual(result["band"], "long_shot")

    def test_masters_only_posting(self):
        req = {**self.req, "degree_levels": ["master", "phd"]}
        self.assertEqual(odds.score(self.profile, req, "", "typical")["band"], "long_shot")

    def test_flexible_major(self):
        req = odds.read_rules(JOB.replace("Computer Science or a related field", "Computer Science"))
        self.assertFalse(req["majors_flexible"])
        self.assertTrue(self.req["majors_flexible"])
        econ = {**self.profile, "major": "Economics"}
        strict = odds.score(econ, req, "", "typical")
        loose = odds.score(econ, self.req, "", "typical")
        edu = lambda r: [p for p in r["parts"] if p["key"] == "education"][0]["points"]
        self.assertGreater(edu(loose), edu(strict))

    def test_selective_company_rules(self):
        self.assertEqual(odds.score(self.profile, self.req, RESUME, "selective")["band"], "competitive")
        strong = {**self.profile, "skills": self.profile["skills"] + ["REST APIs", "Kubernetes", "Go"],
                  "internships": 2, "projects": 4, "gpa": 3.9}
        result = odds.score(strong, self.req, RESUME, "selective")
        self.assertGreaterEqual(result["score"], 85)
        self.assertEqual(result["band"], "strong")    # 85+ keeps its band at a selective company

    def test_sponsorship_wording(self):
        cases = {
            "We are unable to sponsor visas for this role.": "not_available",
            "Applicants must be authorized to work in the US without current or future sponsorship.": "not_available",
            "Visa sponsorship is available for this position.": "available",
            "We love interns.": "not_mentioned",
        }
        for sentence, expected in cases.items():
            self.assertEqual(odds.read_rules(JOB.split("Globex will")[0] + sentence)["sponsorship"], expected,
                             sentence)

    def test_graduation_wording(self):
        def window(sentence):
            r = odds.read_rules("Intern posting\n" + sentence + "\n" + "Python and SQL experience. " * 4)
            return r["grad_earliest"], r["grad_latest"]
        self.assertEqual(window("Must be graduating by June 2027."), (None, "2027-06"))
        self.assertEqual(window("Open to the class of 2027."), ("2027-01", "2027-12"))

    def test_track_record_and_facts(self):
        history = {"family": "Software engineering", "family_applied": 20, "family_forward": 3,
                   "family_forward_pct": 15, "company_history": []}
        result = odds.score(self.profile, self.req, RESUME, "elite", history)
        facts = odds.facts(result, "Globex", "SWE Intern")
        self.assertIn("3 of 20", facts)
        self.assertIn("VERDICT", facts)
        self.assertIn("Very selective", facts)
        self.assertIn("REST APIs", facts)     # listed as a gap


class MoreApiTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        os.environ["SHOWCASE_DB"] = os.path.join(self.dir.name, "test.db")
        ai.forget_status()
        self.c = TestClient(app)
        self.c.put("/api/settings", json={"ai_url": "", "ai_fallback": False})

    def tearDown(self):
        os.environ.pop("SHOWCASE_DB", None)
        self.dir.cleanup()

    def test_settings_validation(self):
        self.assertEqual(self.c.put("/api/settings", json={"ai_url": "ftp://x"}).status_code, 400)
        self.assertEqual(self.c.put("/api/settings", json={"ghost_days": 3}).status_code, 422)
        self.assertEqual(self.c.put("/api/settings", json={"theme": "neon"}).status_code, 422)
        saved = self.c.put("/api/settings", json={"ai_url": "100.1.2.3", "ghost_days": 45}).json()
        self.assertEqual((saved["ai_url"], saved["ghost_days"]), ("http://100.1.2.3:11434", 45))

    def test_snooze_and_delete_event(self):
        a = self.c.post("/api/applications", json={"company": "A", "role": "SWE Intern",
                                                   "applied_on": "2026-09-01"}).json()
        self.assertEqual(a["ghost"]["kind"], "ghosted")
        snoozed = self.c.post(f"/api/applications/{a['id']}/snooze?days=14").json()
        self.assertIsNone(snoozed["ghost"])
        moved = self.c.post(f"/api/applications/{a['id']}/status", json={"status": "oa", "on_date": "2026-09-10"}).json()
        oa = [e for e in moved["events"] if e["status"] == "oa"][0]
        back = self.c.delete(f"/api/applications/{a['id']}/events/{oa['id']}").json()
        self.assertEqual(back["status"], "applied")
        self.assertEqual(self.c.get(f"/api/applications/{a['id']}").json()["status"], "applied")
        self.assertEqual(self.c.get("/api/applications/999999").status_code, 404)
        self.assertEqual(self.c.patch("/api/applications/999999", json={"notes": "x"}).status_code, 404)

    def test_profile_validation(self):
        self.assertEqual(self.c.put("/api/profile", json={"gpa": 5.0}).status_code, 422)
        self.assertEqual(self.c.put("/api/profile", json={"grad_month": "May 2027"}).status_code, 422)
        saved = self.c.put("/api/profile", json={"skills": ["Python", " Python", "", "SQL"], "gpa": 3.5,
                                                 "other_roles": 2}).json()
        self.assertEqual(saved["skills"], ["Python", "SQL"])
        self.assertEqual(saved["other_roles"], 2)

    def test_saving_the_profile_keeps_what_the_resume_listed(self):
        up = self.c.post("/api/resume?filename=resume.txt&use_ai=false", content=RESUME.encode()).json()
        self.assertTrue(up["profile"]["highlights"])
        self.c.put("/api/profile", json={"gpa": 3.7, "skills": ["Python"], "grad_month": ""})
        profile = self.c.get("/api/resume").json()["profile"]
        self.assertEqual((profile["gpa"], profile["skills"], profile["grad_month"]), (3.7, ["Python"], None))
        # Fields not sent are untouched.
        self.assertEqual(profile["school"], "State Tech University")
        self.assertEqual(profile["highlights"], up["profile"]["highlights"])
        self.assertEqual(profile["internships"], 1)

    def test_odds_linked_to_an_application(self):
        a = self.c.post("/api/applications", json={"company": "Globex", "role": "SWE Intern"}).json()
        self.c.post("/api/resume?filename=resume.txt&use_ai=false", content=RESUME.encode())
        check = self.c.post("/api/odds", json={"job_text": JOB, "application_id": a["id"]}).json()
        self.assertEqual((check["company"], check["role"]), ("Globex", "SWE Intern"))
        self.assertEqual(check["result"]["selectivity"], "typical")
        again = self.c.post(f"/api/odds/{check['id']}/rescore", json={"selectivity": "elite"}).json()
        self.assertEqual(again["result"]["selectivity"], "elite")
        self.assertEqual(self.c.get("/api/odds").json()[0]["application_id"], a["id"])
        self.assertEqual(self.c.delete(f"/api/odds/{check['id']}").json(), {"ok": True})
        self.assertEqual(self.c.get(f"/api/odds/{check['id']}").status_code, 404)

    def test_short_posting_is_refused(self):
        self.assertEqual(self.c.post("/api/odds", json={"job_text": "too short"}).status_code, 422)

    def test_import_needs_company_and_role_columns(self):
        r = self.c.post("/api/import/commit", json={"text": "a,b\n1,2\n", "mapping": {"company": 0}})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
