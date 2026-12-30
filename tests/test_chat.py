"""Ask AI and the people you know: what the chat sends the model, how its
streamed answer is saved, the number check, and the contacts API."""

import json
import os
import tempfile
import unittest
from datetime import date, timedelta

from showcase import ai, chat
from showcase.api import app as web, settings_of
from showcase.store import Store

from .fake_ollama import CHAT_REPLY, FAIL_AFTER, FakeOllama
from .support import RESUME, local_client


def lines(response):
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


class ChatFactsTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.today = date(2026, 12, 1)
        add = self.store.add_application
        add({"company": "Zillow", "role": "Software Engineer Intern", "status": "applied", "applied_on": "2026-10-23"})
        add({"company": "Zillow", "role": "Product Design Intern", "status": "applied", "applied_on": "2026-11-05"})
        rejected = add({"company": "Initech", "role": "Data Intern", "status": "applied", "applied_on": "2026-09-01"})
        self.store.set_status(rejected, "interview", "2026-09-10")
        self.store.set_status(rejected, "rejected", "2026-09-20")
        add({"company": "Hooli", "role": "SWE Intern", "status": "applied", "applied_on": "2026-08-01"})
        self.store.set_status(4, "rejected", "2026-08-15")
        self.store.add_contact({"company": "Zillow", "kind": "coffee_chat", "note": "Went well"})
        self.store.save_profile({"name": "Jordan Avery", "school": "State Tech University", "gpa": 3.62,
                                 "skills": ["Python", "React"], "internships": 1, "projects": 2})

    def tearDown(self):
        self.store.close()

    def facts(self):
        return chat.facts(self.store, self.today, settings_of(self.store))

    def test_facts_cover_you_your_search_and_the_advice(self):
        text = self.facts()
        self.assertIn("Name: Jordan Avery | School: State Tech University | GPA: 3.62", text)
        self.assertIn("Experience on resume: 1 internship, 0 other roles", text)
        self.assertIn("4 applications to 3 companies since Aug 1, 2026; 2 still open", text)
        self.assertIn("Interviews: 1.", text)
        # The ghost advice, with the coffee chat taken into account.
        self.assertIn("- Zillow, Software Engineer Intern: Applied, no news for 39 days. Advice: Follow up once. "
                      "Why: You had a coffee chat with someone at Zillow.", text)
        self.assertIn('- Zillow: Coffee chat, no name recorded. Note: "Went well"', text)
        self.assertIn("- Zillow | Product Design Intern | Applied | applied Nov 5, 2026 | last news Nov 5, 2026", text)
        self.assertIn("- Initech | Data Intern | Rejected after reaching Interview | applied Sep 1, 2026", text)
        self.assertIn("Other closed applications: 1 rejected.", text)

    def test_an_empty_app_still_has_facts(self):
        empty = Store(":memory:")
        try:
            text = chat.facts(empty, self.today, settings_of(self.store))
        finally:
            empty.close()
        self.assertIn("No resume uploaded yet.", text)
        self.assertIn("No applications yet.", text)
        self.assertIn("None recorded.", text)

    def test_messages_carry_the_facts_and_recent_history(self):
        history = [{"role": "user", "content": "old question " * 400}, {"role": "assistant", "content": "old answer"},
                   {"role": "user", "content": "Which ones are ghosted?"}, {"role": "assistant", "content": "Zillow."}]
        messages = chat.build_messages("FACTS HERE", history, "And now?", self.today)
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("Facts as of Dec 1, 2026:\n\nFACTS HERE", messages[0]["content"])
        self.assertIn("use only the facts below", messages[0]["content"])
        self.assertEqual(messages[-1], {"role": "user", "content": "And now?"})
        self.assertEqual([m["content"] for m in messages[1:-1]],
                         [("old question " * 400)[:chat.MAX_MESSAGE], "old answer", "Which ones are ghosted?",
                          "Zillow."])   # a long message is cut to fit

        long = [{"role": "user", "content": "x" * 3000}, {"role": "assistant", "content": "y" * 3000},
                {"role": "user", "content": "short"}, {"role": "assistant", "content": "z" * 2000}]
        kept = chat.build_messages("F", long, "q", self.today)[1:-1]
        # Only what fits in the history budget, and it starts on a question.
        self.assertEqual([m["role"] for m in kept], ["user", "assistant"])
        self.assertEqual(kept[0]["content"], "short")

    def test_number_check(self):
        known = "39 applications; GPA 3.62; 1,200 students"
        self.assertEqual(chat.unverified("You sent 39 applications with a 3.62 GPA to reach 1200 students.", known), [])
        self.assertEqual(chat.unverified("You have a 45% chance and 12 interviews.", known), ["45", "12"])
        # List numbering and numbers inside words don't count.
        self.assertEqual(chat.unverified("1. Ask about H-1B\n2. Apply in Q3\n3) Use GPT4", known), [])
        self.assertEqual(chat.unverified("Wait 45 days. Then 45 more.", known), ["45"])   # listed once

    def test_number_check_knows_the_same_amount_written_another_way(self):
        for known, answer in (("pays $120,000", "It pays $120k."), ("pays $120k", "It pays 120,000."),
                              ("GPA: 3.8", "Your 3.80 GPA"), ("GPA: 3.80", "Your 3.8 GPA"),
                              ("no news for 21 days", "It's been 3 weeks."), ("a 2-week wait", "Wait 14 days."),
                              ("raised $2.5M", "They raised $2,500,000."), ("nothing", "Look into your 401k.")):
            self.assertEqual(chat.unverified(answer, known), [], answer)
        # Different amounts still stand out, invented salaries included.
        for known, answer, flagged in (("pays $120k", "It pays $150k.", ["$150k"]), ("GPA: 3.8", "Your 3.85 GPA", ["3.85"]),
                                       ("no news for 21 days", "It's been 4 weeks.", ["4"]),
                                       ("21 applications", "It's been 3 weeks.", ["3"]),
                                       ("sent 120", "It pays $120k.", ["$120k"])):
            self.assertEqual(chat.unverified(answer, known), flagged, answer)


class ContactsApiTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        os.environ["SHOWCASE_DB"] = os.path.join(self.dir.name, "test.db")
        ai.forget_status()
        self.c = local_client(web)
        self.c.put("/api/settings", json={"ai_url": "", "ai_fallback": False})

    def tearDown(self):
        os.environ.pop("SHOWCASE_DB", None)
        self.dir.cleanup()

    def test_add_list_and_remove(self):
        made = self.c.post("/api/contacts", json={"company": "Zillow", "kind": "coffee_chat", "name": " Sam Lee ",
                                                  "on_date": "2026-11-10", "note": "Went well"}).json()
        self.assertEqual((made["name"], made["kind_label"], made["on_date"]), ("Sam Lee", "Coffee chat", "2026-11-10"))
        self.c.post("/api/contacts", json={"company": "Redfin", "kind": "recruiter"})
        self.assertEqual(len(self.c.get("/api/contacts").json()), 2)
        self.assertEqual([c["name"] for c in self.c.get("/api/contacts?company=zillow, inc.").json()], ["Sam Lee"])
        self.assertTrue(self.c.delete(f"/api/contacts/{made['id']}").json()["ok"])
        self.assertEqual(self.c.get("/api/contacts?company=Zillow").json(), [])
        self.assertEqual(self.c.delete(f"/api/contacts/{made['id']}").status_code, 404)

    def test_validation(self):
        self.assertEqual(self.c.post("/api/contacts", json={"company": "Zillow", "kind": "bff"}).status_code, 400)
        self.assertEqual(self.c.post("/api/contacts", json={"company": "", "kind": "other"}).status_code, 422)
        future = (date.today() + timedelta(days=3)).isoformat()
        self.assertEqual(self.c.post("/api/contacts", json={"company": "Zillow", "on_date": future}).status_code, 400)
        kinds = [k["key"] for k in self.c.get("/api/meta").json()["contact_kinds"]]
        self.assertEqual(kinds, ["coffee_chat", "recruiter", "referral", "interviewer", "event", "other"])

    def test_a_contact_changes_the_ghost_advice(self):
        applied = (date.today() - timedelta(days=39)).isoformat()
        self.c.post("/api/applications", json={"company": "Zillow", "role": "SWE Intern", "applied_on": applied})
        self.assertEqual(self.c.get("/api/ghosts").json()["ghosted"][0]["advice"]["action"], "let_go")
        self.c.post("/api/contacts", json={"company": "Zillow", "kind": "coffee_chat", "note": "Went well"})
        advice = self.c.get("/api/ghosts").json()["ghosted"][0]["advice"]
        self.assertEqual(advice["action"], "follow_up")
        self.assertIn("You had a coffee chat with someone at Zillow.", advice["why"])


class ChatApiTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        os.environ["SHOWCASE_DB"] = os.path.join(self.dir.name, "test.db")
        ai.forget_status()
        self.fake = FakeOllama().__enter__()
        self.c = local_client(web)
        self.c.put("/api/settings", json={"ai_url": self.fake.url, "ai_fallback": False})
        applied = (date.today() - timedelta(days=39)).isoformat()
        self.c.post("/api/applications", json={"company": "Zillow", "role": "SWE Intern", "applied_on": applied})
        self.c.post("/api/contacts", json={"company": "Zillow", "kind": "coffee_chat", "note": "Went well"})

    def tearDown(self):
        self.fake.__exit__(None, None, None)
        os.environ.pop("SHOWCASE_DB", None)
        ai.forget_status()
        self.dir.cleanup()

    def ask(self, chat_id, content):
        return self.c.post(f"/api/chats/{chat_id}/messages", json={"content": content})

    def test_a_streamed_answer_is_saved_with_its_question(self):
        chat_id = self.c.post("/api/chats").json()["id"]
        response = self.ask(chat_id, "Should I follow up with Zillow?")
        self.assertEqual(response.headers["content-type"], "application/x-ndjson")
        events = lines(response)
        deltas = [e["delta"] for e in events if "delta" in e]
        self.assertGreater(len(deltas), 3)                       # it came in pieces
        self.assertEqual("".join(deltas), CHAT_REPLY)
        done = events[-1]
        self.assertTrue(done["done"])
        self.assertEqual(done["title"], "Should I follow up with Zillow?")
        self.assertEqual(done["message"]["content"], CHAT_REPLY)
        self.assertEqual(done["message"]["model"], "qwen3:14b")
        self.assertEqual(done["message"]["unverified"], ["45"])   # invented by the model

        sent = self.fake.requests[-1]
        self.assertIs(sent["stream"], True)
        self.assertIs(sent["think"], False)
        system = sent["messages"][0]["content"]
        self.assertIn("Zillow | SWE Intern | Applied", system)
        self.assertIn("Advice: Follow up once", system)
        self.assertIn('Note: "Went well"', system)
        self.assertEqual(sent["messages"][-1], {"role": "user", "content": "Should I follow up with Zillow?"})

        saved = self.c.get(f"/api/chats/{chat_id}").json()
        self.assertEqual([m["role"] for m in saved["messages"]], ["user", "assistant"])
        listed = self.c.get("/api/chats").json()
        self.assertEqual((listed[0]["id"], listed[0]["messages"]), (chat_id, 2))

    def test_follow_up_questions_send_the_conversation(self):
        chat_id = self.c.post("/api/chats").json()["id"]
        self.ask(chat_id, "Should I follow up with Zillow?")
        self.ask(chat_id, "What would you say in 45 words?")
        sent = self.fake.requests[-1]["messages"]
        self.assertEqual([m["role"] for m in sent], ["system", "user", "assistant", "user"])
        self.assertEqual(sent[2]["content"], CHAT_REPLY)
        # A number you used yourself isn't flagged.
        last = self.c.get(f"/api/chats/{chat_id}").json()["messages"][-1]
        self.assertEqual(last["unverified"], [])
        # The title stays the first question.
        self.assertEqual(self.c.get(f"/api/chats/{chat_id}").json()["title"], "Should I follow up with Zillow?")

    def test_an_answer_that_breaks_off_saves_nothing(self):
        self.fake.reply = lambda body: "Half an answer" + FAIL_AFTER + "model crashed"
        chat_id = self.c.post("/api/chats").json()["id"]
        events = lines(self.ask(chat_id, "Hello?"))
        self.assertEqual(events[-1], {"error": "The AI stopped: model crashed"})
        self.assertEqual(self.c.get(f"/api/chats/{chat_id}").json()["messages"], [])

    def test_older_models_are_retried_without_think(self):
        self.fake.reject_think = True
        chat_id = self.c.post("/api/chats").json()["id"]
        self.assertTrue(lines(self.ask(chat_id, "Hello?"))[-1]["done"])
        self.assertNotIn("think", self.fake.requests[-1])

    def test_errors(self):
        chat_id = self.c.post("/api/chats").json()["id"]
        self.assertEqual(self.ask(chat_id, "   ").status_code, 400)
        self.assertEqual(self.ask(chat_id, "").status_code, 422)
        self.assertEqual(self.ask(999999, "Hello?").status_code, 404)
        self.c.put("/api/settings", json={"ai_url": ""})
        off = self.ask(chat_id, "Hello?")
        self.assertEqual(off.status_code, 503)
        self.assertIn("The AI is off", off.json()["detail"])

    def test_delete_a_chat(self):
        chat_id = self.c.post("/api/chats").json()["id"]
        self.ask(chat_id, "Hello?")
        self.assertTrue(self.c.delete(f"/api/chats/{chat_id}").json()["ok"])
        self.assertEqual(self.c.get(f"/api/chats/{chat_id}").status_code, 404)
        self.assertEqual(self.c.delete(f"/api/chats/{chat_id}").status_code, 404)
        self.assertEqual(self.c.get("/api/chats").json(), [])


class ResumeFactsTest(unittest.TestCase):
    def test_the_resume_feeds_the_chat(self):
        with tempfile.TemporaryDirectory() as folder:
            os.environ["SHOWCASE_DB"] = os.path.join(folder, "test.db")
            try:
                c = local_client(web)
                c.put("/api/settings", json={"ai_url": "", "ai_fallback": False})
                c.post("/api/resume?filename=resume.txt&use_ai=false", content=RESUME.encode())
                store = Store(os.environ["SHOWCASE_DB"])
                try:
                    text = chat.facts(store, date.today(), settings_of(store))
                finally:
                    store.close()
            finally:
                os.environ.pop("SHOWCASE_DB", None)
        self.assertIn("School: State Tech University", text)
        self.assertIn("Skills on resume:", text)
        self.assertIn("Python", text)


if __name__ == "__main__":
    unittest.main()
