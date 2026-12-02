"""What the Ghosted page tells you to do about each silent application:
follow up, wait, or let it go (and whether to reapply next season)."""

import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta

from fastapi.testclient import TestClient

from showcase import ai, insights
from showcase.api import app as web
from showcase.store import Store

TODAY = date(2026, 11, 30)


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


class Apps:
    """Builds application dicts shaped like Store.list_applications()."""

    def __init__(self):
        self.next_id = 1

    def make(self, company="Globex", role="Software Intern", status="applied", applied=40, events=(),
             followed=None, estimated=False):
        evs = [{"id": 1, "status": "applied", "on_date": ago(applied), "estimated": False, "note": ""}]
        for i, (st, days) in enumerate(events, start=2):
            evs.append({"id": i, "status": st, "on_date": ago(days), "estimated": estimated, "note": ""})
        app = {"id": self.next_id, "company": company, "role": role, "status": status, "applied_on": ago(applied),
               "snoozed_until": None, "followed_up_on": ago(followed) if followed is not None else None, "events": evs}
        self.next_id += 1
        return app


def advise(app, apps=(), answer_days=(), me="", contacts=()):
    state = insights.ghost_state(app, TODAY)
    assert state and state["kind"] != "quiet", state
    return insights.ghost_advice(app, state, [app, *apps], TODAY, list(answer_days), me, list(contacts))


def person(company="Zillow", kind="coffee_chat", name="", on=None, note=""):
    return {"id": 1, "company": company, "name": name, "kind": kind, "on_date": ago(on) if on is not None else None,
            "note": note, "created_at": "x"}


class GhostAdviceTest(unittest.TestCase):
    def setUp(self):
        self.a = Apps()

    def test_stalled_after_an_interview_means_follow_up(self):
        app = self.a.make(status="interview", applied=50, events=[("interview", 25)])
        advice = advise(app, me="Jordan Avery")
        self.assertEqual(advice["action"], "follow_up")
        self.assertEqual(advice["label"], "Follow up once")
        self.assertIn("No news for 25 days since your interview.", advice["why"])
        self.assertIn("December 10", advice["steps"][-1])   # today + 10 days to answer
        note = advice["note"]
        self.assertIn("Software Intern", note)
        self.assertIn("I enjoyed my interview", note)
        self.assertIn("joining Globex", note)
        self.assertTrue(note.startswith("Hi [name],"))
        self.assertTrue(note.endswith("Jordan Avery"))

    def test_note_without_a_name_leaves_a_blank_to_fill(self):
        app = self.a.make(status="oa", applied=40, events=[("oa", 30)])
        advice = advise(app)
        self.assertIn("Asking where things stand after an assessment is normal and costs you nothing.", advice["why"])
        self.assertIn("after the online assessment", advice["note"])
        self.assertTrue(advice["note"].endswith("[Your name]"))

    def test_a_recent_follow_up_means_wait_for_it(self):
        app = self.a.make(status="interview", applied=50, events=[("interview", 25)], followed=4)
        advice = advise(app)
        self.assertEqual(advice["action"], "wait")
        self.assertEqual(advice["wait_until"], ago(4 - 10))   # 10 days after the follow-up
        self.assertIn("You followed up on November 26.", advice["why"])
        self.assertIsNone(advice["note"])

    def test_an_unanswered_follow_up_means_let_go(self):
        cold = self.a.make(applied=45, followed=12)
        advice = advise(cold)
        self.assertEqual(advice["action"], "let_go")
        self.assertIn("You followed up on November 18 and heard nothing in the 12 days since.", advice["why"])

        # Same silence after an interview: still let go, but they were interested once.
        warm = self.a.make(status="interview", applied=60, events=[("interview", 30)], followed=12)
        advice = advise(warm)
        self.assertEqual(advice["action"], "reapply")
        self.assertEqual(advice["label"], "Let it go, reapply next season")
        self.assertTrue(any("You reached an interview here" in w for w in advice["why"]))

    def test_a_follow_up_from_before_the_latest_news_does_not_count(self):
        # Nudged them 30 days ago, then got an interview 25 days ago: that nudge is old news.
        app = self.a.make(status="interview", applied=50, events=[("interview", 25)], followed=30)
        self.assertEqual(advise(app)["action"], "follow_up")

    def test_cold_application_with_no_contact_means_let_go(self):
        advice = advise(self.a.make(applied=40))
        self.assertEqual(advice["action"], "let_go")
        self.assertIn("You haven't recorded talking to anyone at Globex, so there's no one to follow up with.", advice["why"])
        self.assertIsNone(advice["note"])
        self.assertIsNone(advice["wait_until"])

    def test_two_months_of_silence_means_let_go_even_mid_process(self):
        self.assertEqual(advise(self.a.make(applied=75))["action"], "let_go")
        oa = self.a.make(status="oa", applied=80, events=[("oa", 65)])
        self.assertEqual(advise(oa)["action"], "let_go")   # an OA alone isn't "they liked you"

    def test_your_own_reply_times_can_say_wait(self):
        # Your companies are slow: 3 of 10 answers came after day 35, and 9 in 10 by day 50.
        days = [5, 9, 12, 15, 20, 26, 33, 38, 50, 58]
        advice = advise(self.a.make(applied=35), answer_days=days)
        self.assertEqual(advice["action"], "wait")
        self.assertEqual(advice["wait_until"], ago(35 - 50))
        self.assertIn("Waiting until December 15 costs you nothing.", advice["steps"][0])   # applied Oct 26 + 50 days
        self.assertIn("3 of the 10 answers you've received took longer than 35 days.", advice["why"])

        # Past day 50 the same history says let go, and says why.
        advice = advise(self.a.make(applied=55), answer_days=days)
        self.assertEqual(advice["action"], "let_go")
        self.assertIn("9 in 10 of the answers you've received came within 50 days.", advice["why"])

    def test_too_few_replies_to_judge_timing(self):
        advice = advise(self.a.make(applied=35), answer_days=[40, 45, 50])   # under 5 answers
        self.assertEqual(advice["action"], "let_go")

    def test_a_company_that_answered_you_before_is_worth_a_nudge(self):
        before = self.a.make(company="Globex, Inc.", role="Data Intern", status="rejected", applied=200,
                             events=[("rejected", 180)])
        advice = advise(self.a.make(company="globex", applied=40), [before])
        self.assertEqual(advice["action"], "follow_up")
        self.assertIn("globex has answered you before, about Data Intern.", advice["why"])
        self.assertIn("I applied for the Software Intern position on October 21", advice["note"])

    def test_another_live_process_there_means_ask_that_recruiter(self):
        other = self.a.make(role="ML Intern", status="interview", applied=30, events=[("interview", 5)])
        advice = advise(self.a.make(applied=40), [other])
        self.assertEqual(advice["action"], "follow_up")
        self.assertIn("You're at the interview stage with Globex for ML Intern.", advice["why"])
        self.assertIn("Thanks again for your help with the ML Intern process.", advice["note"])

    def test_reaching_far_elsewhere_there_means_reapply(self):
        other = self.a.make(role="Data Intern", status="rejected", applied=300, events=[("final", 280), ("rejected", 270)])
        advice = advise(self.a.make(applied=70), [other])
        self.assertEqual(advice["action"], "reapply")
        self.assertTrue(any("You reached the final round with them for Data Intern" in w for w in advice["why"]))
        self.assertIn("thank-you", advice["steps"][1])
        self.assertIn("When Globex posts next season's internships", advice["steps"][2])

    def test_other_companies_do_not_count(self):
        other = self.a.make(company="Globex Labs", role="ML Intern", status="interview", applied=30,
                            events=[("interview", 5)])
        self.assertEqual(advise(self.a.make(applied=40), [other])["action"], "let_go")

    def test_company_names_match_loosely(self):
        self.assertEqual(insights.company_key("Globex, Inc."), insights.company_key("globex"))
        self.assertEqual(insights.company_key("Initech LLC"), insights.company_key("INITECH"))
        self.assertNotEqual(insights.company_key("Globex Labs"), insights.company_key("Globex"))
        self.assertEqual(insights.company_key("Coinbase"), "coinbase")   # "co" only goes as a whole word

    def test_report_orders_by_what_to_do_and_counts_it(self):
        apps = [
            self.a.make(company="Initech", applied=45),                                         # let go
            self.a.make(company="Hooli", status="screen", applied=40, events=[("screen", 22)]),  # follow up
            self.a.make(company="Umbrella", applied=80),                                         # let go
            self.a.make(company="Vandelay", applied=16),                                         # going quiet
        ]
        report = insights.ghost_report(apps, TODAY)
        self.assertEqual(report["todo"], {"follow_up": 1, "wait": 0, "reapply": 0, "let_go": 2})
        self.assertEqual([r["company"] for r in report["ghosted"]], ["Umbrella", "Initech"])
        self.assertEqual(report["stalled"][0]["advice"]["action"], "follow_up")
        self.assertNotIn("advice", report["quiet"][0])


class PeopleYouKnowTest(unittest.TestCase):
    """A coffee chat, recruiter or referral at the company changes the advice."""

    def setUp(self):
        self.a = Apps()
        self.app = self.a.make(company="Zillow", role="Software Engineer Intern", applied=39)

    def test_without_anyone_recorded_it_says_so(self):
        advice = advise(self.app)
        self.assertEqual(advice["action"], "let_go")
        self.assertIn("You haven't recorded talking to anyone at Zillow, so there's no one to follow up with.",
                      advice["why"])

    def test_a_coffee_chat_means_ask_that_person(self):
        advice = advise(self.app, me="Jordan Avery", contacts=[person(note="Went well")])
        self.assertEqual(advice["action"], "follow_up")
        self.assertIn("You had a coffee chat with someone at Zillow.", advice["why"])
        self.assertIn("Your note: “Went well”", advice["why"])
        self.assertEqual(advice["steps"][0], "Message the person you had a coffee chat with: say you applied for "
                                             "Software Engineer Intern and ask if they can check on it or refer you.")
        note = advice["note"]
        self.assertTrue(note.startswith("Hi [name],\n\nThanks again for taking the time to chat."))
        self.assertIn("I applied for the Software Engineer Intern position on October 22", note)
        self.assertIn("refer me if that's possible", note)
        self.assertTrue(note.endswith("Jordan Avery"))

    def test_a_named_dated_contact_is_used_by_name(self):
        advice = advise(self.app, contacts=[person(name="Sam Lee", on=20)])
        self.assertIn("You had a coffee chat with Sam Lee at Zillow on November 10.", advice["why"])
        self.assertTrue(advice["steps"][0].startswith("Message Sam Lee:"))
        self.assertTrue(advice["note"].startswith("Hi Sam,\n\nThanks again for taking the time to chat on November 10."))

    def test_a_referral_comes_before_a_coffee_chat(self):
        people = [person(name="Sam Lee", on=5), person(kind="referral", name="Ana Ruiz", on=40)]
        advice = advise(self.app, contacts=people)
        self.assertIn("Ana Ruiz at Zillow referred you on October 21.", advice["why"])
        self.assertIn("Thanks again for referring me for the Software Engineer Intern position.", advice["note"])
        self.assertIn("say you haven't heard back", advice["steps"][0])

    def test_a_recruiter_is_asked_for_the_right_person(self):
        advice = advise(self.app, contacts=[person(kind="recruiter", name="Kim Park")])
        self.assertIn("You've talked with Kim Park, a recruiter at Zillow.", advice["why"])
        self.assertIn("point me to the right person", advice["note"])

    def test_people_at_other_companies_do_not_count(self):
        self.assertEqual(advise(self.app, contacts=[person(company="Redfin")])["action"], "let_go")
        # The same company written differently still counts.
        self.assertEqual(advise(self.app, contacts=[person(company="Zillow, Inc.")])["action"], "follow_up")

    def test_after_two_months_a_contact_means_reapply_with_their_help(self):
        old = self.a.make(company="Zillow", applied=70)
        advice = advise(old, contacts=[person(name="Sam Lee")])
        self.assertEqual(advice["action"], "reapply")
        self.assertIn("You had a coffee chat with Sam Lee at Zillow.", advice["why"])
        self.assertIn("Stay in touch with Sam Lee", advice["steps"][1])

    def test_mid_process_still_goes_to_the_recruiter_with_a_word_from_them(self):
        stalled = self.a.make(company="Zillow", status="interview", applied=50, events=[("interview", 25)])
        advice = advise(stalled, contacts=[person(name="Sam Lee")])
        self.assertEqual(advice["action"], "follow_up")
        self.assertTrue(advice["steps"][0].startswith("Email your recruiter or interviewer"))
        self.assertEqual(advice["steps"][1], "You could also ask Sam Lee to put in a word.")

    def test_report_passes_contacts_through(self):
        report = insights.ghost_report([self.app], TODAY, contacts=[person()])
        self.assertEqual(report["ghosted"][0]["advice"]["action"], "follow_up")
        self.assertEqual(report["todo"]["follow_up"], 1)


class FollowUpApiTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        os.environ["SHOWCASE_DB"] = os.path.join(self.dir.name, "test.db")
        ai.forget_status()
        self.c = TestClient(web)
        self.c.put("/api/settings", json={"ai_url": "", "ai_fallback": False})

    def tearDown(self):
        os.environ.pop("SHOWCASE_DB", None)
        self.dir.cleanup()

    def test_ghosts_come_with_advice_and_following_up_hides_one(self):
        today = date.today()
        self.c.put("/api/profile", json={"name": "Jordan Avery"})
        a = self.c.post("/api/applications", json={
            "company": "Hooli", "role": "Backend Intern",
            "applied_on": (today - timedelta(days=50)).isoformat()}).json()
        self.c.post(f"/api/applications/{a['id']}/status",
                    json={"status": "interview", "on_date": (today - timedelta(days=25)).isoformat()})

        row = self.c.get("/api/ghosts").json()["stalled"][0]
        self.assertEqual(row["advice"]["action"], "follow_up")
        self.assertTrue(row["advice"]["note"].endswith("Jordan Avery"))

        done = self.c.post(f"/api/applications/{a['id']}/followed-up").json()
        self.assertEqual(done["followed_up_on"], today.isoformat())
        self.assertIsNone(done["ghost"])   # hidden for the 10 days they get to answer
        self.assertEqual(done["snoozed_until"], (today + timedelta(days=10)).isoformat())
        self.assertEqual(self.c.get("/api/ghosts").json()["stalled"], [])
        self.assertEqual(self.c.post("/api/applications/999999/followed-up").status_code, 404)


class MigrationTest(unittest.TestCase):
    def test_older_databases_get_the_new_column(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "old.db")
            old = sqlite3.connect(path)
            old.executescript("""
                CREATE TABLE applications (id INTEGER PRIMARY KEY, company TEXT NOT NULL, role TEXT NOT NULL,
                    location TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
                    applied_on TEXT, notes TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'manual',
                    snoozed_until TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                INSERT INTO applications (company, role, status, applied_on, created_at, updated_at)
                    VALUES ('Initech', 'SWE Intern', 'applied', '2026-09-01', 'x', 'x');
            """)
            old.commit()
            old.close()
            store = Store(path)
            try:
                [app] = store.list_applications()
                self.assertEqual(app["company"], "Initech")
                self.assertIsNone(app["followed_up_on"])
                store.update_application(app["id"], {"followed_up_on": "2026-11-01"})
                self.assertEqual(store.get_application(app["id"])["followed_up_on"], "2026-11-01")
            finally:
                store.close()
            Store(path).close()   # opening again doesn't try to add it twice


if __name__ == "__main__":
    unittest.main()
