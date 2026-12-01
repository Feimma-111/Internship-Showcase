import unittest
from datetime import date

from showcase import importer, insights, odds, resume
from showcase.models import normalize_status, parse_date, parse_month
from showcase.skills import canonical, find_skills, has_skill, normalize_requested
from showcase.store import Store

from .support import CSV, JOB, RESUME


class ModelsTest(unittest.TestCase):
    def test_status_words(self):
        cases = {
            "Interviewing": "interview", "Online Assessment": "oa", "Rejected": "rejected", "Offer": "offer",
            "Saved": "saved", "Applied": "applied", "Final Round": "final", "Phone Screen": "screen",
            "Withdrawn": "withdrawn", "Offer Accepted": "accepted", "Not selected": "rejected", "???": None,
        }
        for text, expected in cases.items():
            self.assertEqual(normalize_status(text), expected, text)

    def test_dates(self):
        self.assertEqual(parse_date("9/14/2026"), date(2026, 9, 14))
        self.assertEqual(parse_date("2026-09-14T10:00:00Z"), date(2026, 9, 14))
        self.assertEqual(parse_date("Sep 14, 2026"), date(2026, 9, 14))
        self.assertEqual(parse_date("14 September 2026"), date(2026, 9, 14))
        self.assertIsNone(parse_date("soon"))
        self.assertEqual(parse_month("Expected May 2027"), "2027-05")
        self.assertEqual(parse_month("Spring 2027"), "2027-05")
        self.assertEqual(parse_month("Dec. '26"), "2026-12")


class SkillsTest(unittest.TestCase):
    def test_noisy_words_are_not_skills(self):
        text = "We go above and beyond. Excel at teamwork. Starting Spring 2027."
        self.assertEqual(find_skills(text), [])

    def test_aliases_and_implied(self):
        self.assertEqual(canonical("reactjs"), "React")
        self.assertEqual(canonical("Postgres"), "PostgreSQL")
        self.assertTrue(has_skill("JavaScript", ["Next.js"]))
        self.assertTrue(has_skill("SQL", ["PostgreSQL"]))
        self.assertFalse(has_skill("Kubernetes", ["Docker"]))

    def test_requested_phrases(self):
        self.assertEqual(normalize_requested(["Experience with React or Vue", "Strong communication"]), ["React", "Vue"])


class ResumeTest(unittest.TestCase):
    def test_rules_reading(self):
        parsed = resume.read_rules(RESUME)
        self.assertEqual(parsed["name"], "Jordan Avery")
        self.assertEqual(parsed["school"], "State Tech University")
        self.assertEqual(parsed["degree"], "bachelor")
        self.assertEqual(parsed["grad_month"], "2027-05")
        self.assertEqual(parsed["gpa"], 3.62)
        self.assertEqual(parsed["internships"], 1)
        self.assertEqual(parsed["projects"], 2)
        for skill in ("Python", "FastAPI", "PostgreSQL", "PyTorch", "React", "Docker", "AWS"):
            self.assertIn(skill, parsed["skills"])
        self.assertTrue(any("35%" in h for h in parsed["highlights"]))

    def test_ai_claims_are_checked_against_the_text(self):
        rules = resume.read_rules(RESUME)
        ai = {"name": "Jordan Avery", "school": "Harvard", "gpa": 3.95, "graduation": "May 2027",
              "skills": ["Rust", "FastAPI", "Linux"], "experiences": [], "projects": [],
              "highlights": ["Cut report runtime by 35%", "Grew revenue 400%"]}
        merged = resume.merge(rules, ai, RESUME)
        self.assertEqual(merged["school"], "State Tech University")   # not in the resume
        self.assertEqual(merged["gpa"], 3.62)                          # 3.95 isn't in the resume
        self.assertNotIn("Rust", merged["skills"])
        self.assertEqual(merged["highlights"], ["Cut report runtime by 35%"])

    def test_docx(self):
        import io
        import zipfile
        body = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in RESUME.split("\n"))
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               f"<w:body>{body.replace('&', '&amp;')}</w:body></w:document>")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("word/document.xml", xml)
        text = resume.extract_text("resume.docx", buf.getvalue())
        self.assertIn("State Tech University", text)

    def test_rejects_unreadable(self):
        with self.assertRaises(resume.ResumeError):
            resume.extract_text("resume.txt", b"too short")
        with self.assertRaises(resume.ResumeError):
            resume.extract_text("resume.png", b"\x89PNG" + b"0" * 200)


class OddsTest(unittest.TestCase):
    def setUp(self):
        self.profile = {**resume.profile_from(resume.read_rules(RESUME), {}), "needs_sponsorship": False}

    def test_reads_requirements(self):
        req = odds.read_rules(JOB)
        self.assertEqual(req["min_gpa"], 3.0)
        self.assertEqual((req["grad_earliest"], req["grad_latest"]), ("2026-12", "2027-06"))
        self.assertEqual(req["sponsorship"], "not_available")
        for skill in ("Python", "Java", "SQL", "REST APIs"):
            self.assertIn(skill, req["required_skills"])
        for skill in ("Kubernetes", "Go", "AWS"):
            self.assertIn(skill, req["preferred_skills"])
        self.assertIn("Computer Science", req["majors"])

    def test_good_fit(self):
        result = odds.score(self.profile, odds.read_rules(JOB), RESUME, "typical")
        self.assertEqual([g["status"] for g in result["gates"]], ["pass", "pass", "pass"])
        self.assertIn("don't need sponsorship", result["gates"][-1]["detail"])
        self.assertGreaterEqual(result["score"], 75)
        self.assertEqual(result["band"], "strong")
        self.assertEqual(sum(p["max"] for p in result["parts"]), 100)
        # Not saying whether you need sponsorship leaves that requirement open.
        unsure = odds.score({**self.profile, "needs_sponsorship": None}, odds.read_rules(JOB), RESUME, "typical")
        self.assertEqual(unsure["gates"][-1]["status"], "unknown")

    def test_selectivity_lowers_the_band(self):
        result = odds.score(self.profile, odds.read_rules(JOB), RESUME, "elite")
        self.assertEqual(result["band"], "competitive")

    def test_failed_requirement_is_a_long_shot(self):
        profile = {**self.profile, "needs_sponsorship": True}
        result = odds.score(profile, odds.read_rules(JOB), RESUME, "typical")
        self.assertEqual(result["band"], "long_shot")
        self.assertIn("fail", [g["status"] for g in result["gates"]])
        late = {**self.profile, "grad_month": "2028-05"}
        self.assertEqual(odds.score(late, odds.read_rules(JOB), RESUME, "typical")["band"], "long_shot")

    def test_ai_requirements_need_support_in_the_posting(self):
        rules = odds.read_rules(JOB)
        merged = odds.merge_ai(rules, {"company": "Globex Corporation", "role": "Software Engineering Intern",
                                        "required_skills": ["Python", "Haskell"], "preferred_skills": ["Go"],
                                        "min_gpa": 3.5, "sponsorship": "available"}, JOB)
        self.assertNotIn("Haskell", merged["required_skills"])
        self.assertEqual(merged["min_gpa"], 3.0)
        self.assertEqual(merged["sponsorship"], "not_available")
        self.assertEqual(merged["company"], "Globex Corporation")

    def test_selectivity_guess(self):
        self.assertEqual(odds.guess_selectivity("Google LLC"), "elite")
        self.assertEqual(odds.guess_selectivity("Jane Street"), "elite")
        self.assertEqual(odds.guess_selectivity("Snapdragon Farms"), "typical")
        self.assertEqual(odds.guess_selectivity("Bloomberg"), "selective")

    def test_template_summary(self):
        result = odds.score(self.profile, odds.read_rules(JOB), RESUME, "typical")
        summary = odds.template_summary(result)
        self.assertTrue(summary["headline"])
        self.assertTrue(summary["next_steps"])


class ImportAndInsightsTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.today = date(2026, 11, 30)

    def tearDown(self):
        self.store.close()

    def test_import_guesses_columns(self):
        preview = importer.preview(CSV)
        m = preview["mapping"]
        self.assertEqual([m["company"], m["role"], m["status"], m["applied_on"], m["updated_on"], m["location"], m["url"]],
                         [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(preview["problems"], 1)

    def test_import_and_reimport(self):
        mapping = importer.preview(CSV)["mapping"]
        first = importer.commit(self.store, CSV, mapping, self.today)
        self.assertEqual(first["added"], 6)
        self.assertEqual(len(first["skipped"]), 1)
        again = importer.commit(self.store, CSV, mapping, self.today)
        self.assertEqual(again["added"], 0)
        self.assertEqual(again["updated"], 0)
        # A newer export moves Initech forward, and a stale one doesn't undo it.
        newer = CSV.replace("Initech,Backend Intern,Applied", "Initech,Backend Intern,Final Round")
        self.assertEqual(importer.commit(self.store, newer, mapping, self.today)["changes"],
                         ["Initech: Applied → Final round"])
        importer.commit(self.store, CSV, mapping, self.today)
        self.assertEqual(self.store.find_application("initech", "backend intern")["status"], "final")

    def test_overview_and_ghosts(self):
        importer.commit(self.store, CSV, importer.preview(CSV)["mapping"], self.today)
        apps = self.store.list_applications()
        data = insights.overview(apps, self.today)
        self.assertEqual(data["counts"], {"applied": 5, "heard": 4, "forward": 3, "interview": 2, "final": 1,
                                          "offer": 1})
        self.assertEqual(data["wins"][0]["company"], "Stark Industries")
        self.assertEqual(data["saved"], 1)

        report = insights.ghost_report(apps, self.today)
        self.assertEqual([g["company"] for g in report["ghosted"]], ["Initech"])
        # Hooli's OA date wasn't in the file, so its clock started at import (today).
        self.assertEqual([g["company"] for g in report["stalled"]], ["Globex"])
        self.assertEqual(report["judged"], 5)
        self.assertEqual(report["never_answered"], 1)
        timing = report["timing"]
        self.assertEqual(timing["samples"], 3)   # Globex, Umbrella, Stark had real answer dates

    def test_snooze_and_close(self):
        app_id = self.store.add_application({"company": "A", "role": "SWE Intern", "applied_on": "2026-09-01"})
        app = self.store.get_application(app_id)
        self.assertEqual(insights.ghost_state(app, self.today)["kind"], "ghosted")
        self.store.update_application(app_id, {"snoozed_until": "2026-12-14"})
        self.assertIsNone(insights.ghost_state(self.store.get_application(app_id), self.today))
        self.store.set_status(app_id, "rejected", "2026-11-29")
        app = self.store.get_application(app_id)
        self.assertIsNone(insights.ghost_state(app, self.today))
        self.assertTrue(insights.heard_back(app))
        self.assertEqual(insights.response_days(app), 89)

    def test_furthest_stage_survives_rejection(self):
        app_id = self.store.add_application({"company": "B", "role": "Data Intern", "applied_on": "2026-09-01"})
        self.store.set_status(app_id, "interview", "2026-09-15")
        self.store.set_status(app_id, "rejected", "2026-09-30")
        app = self.store.get_application(app_id)
        self.assertEqual(insights.furthest(app), "interview")
        self.assertTrue(insights.moved_forward(app))

    def test_track_record(self):
        importer.commit(self.store, CSV, importer.preview(CSV)["mapping"], self.today)
        record = odds.track_record(self.store.list_applications(), "Globex", "Software Engineer Intern")
        self.assertEqual(record["family"], "Software engineering")
        self.assertEqual(record["family_applied"], 3)
        self.assertEqual(record["family_forward"], 2)
        self.assertEqual(len(record["company_history"]), 1)


if __name__ == "__main__":
    unittest.main()
