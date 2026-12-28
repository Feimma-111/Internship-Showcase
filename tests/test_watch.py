"""The listings watcher: filters, what gets sent, and never sending or losing
a listing twice. The list and the notification service are a small web server
on this computer."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from showcase import watch
from showcase.store import Store


def listing(id, title="Software Engineer Intern", company="Globex", **more):
    return {"id": id, "title": title, "company_name": company, "active": True, "is_visible": True, "source": "Simplify",
            "terms": ["Summer 2027"], "degrees": ["Bachelor's"], "locations": ["Austin, TX"], "date_posted": 1000,
            "url": "https://example.com/" + id, **more}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        t = self.server.test
        if t.feed_status != 200:
            self.send_response(t.feed_status); self.end_headers(); return
        body = json.dumps(t.feed).encode()
        etag = f'"{hash(body)}"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304); self.end_headers(); return
        self.send_response(200); self.send_header("ETag", etag); self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        t = self.server.test
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ok = t.sends_allowed > 0
        t.sends_allowed -= 1
        if ok:
            t.sent.append(body)
        self.send_response(200 if ok else 500); self.end_headers()

    def log_message(self, *args):
        pass


class FilterTest(unittest.TestCase):
    def check(self, expected, config=None, **row):
        self.assertEqual(watch.matches(listing("a", **row), {**watch.DEFAULTS, **(config or {})}), expected, row)

    def test_roles_are_whole_words(self):
        self.check(True, title="Full-Stack Engineering Intern")
        self.check(True, title="AI/Digital Intern")
        self.check(False, title="Retail Intern")
        self.check(False, title="Software Engineer Intern, PhD")
        self.check(False, title="Mechanical Engineer Intern")

    def test_season(self):
        self.check(False, terms=["Fall 2026"])
        self.check(True, terms=["Fall 2026", "Summer 2027"])
        self.check(False, terms=["N/A"])
        self.check(True, terms=["N/A"], config={"include_unlisted_terms": True})
        self.check(True, terms=["N/A"], title="Software Intern (Summer 2027)")

    def test_degree_and_country(self):
        self.check(False, degrees=["PhD"])
        self.check(True, degrees=[])
        for place, ok in (("NYC", True), ("Remote in USA", True), ("Seattle, WA", True), ("Toronto, ON, Canada", False),
                          ("London, UK", False), ("Remote in Canada", False)):
            self.check(ok, locations=[place])
        self.check(True, locations=["London, UK", "SF"])
        self.check(True, locations=["London, UK"], config={"us_only": False})

    def test_favorites_first_and_offices_merged(self):
        config = {**watch.DEFAULTS, "favorite_places": ["WA"]}
        rows = watch.pick([listing("a", company="Newer", date_posted=9), listing("b", date_posted=1),
                           listing("c", locations=["Seattle, WA"], date_posted=1)], config)
        self.assertEqual([r["company_name"] for r in rows], ["Globex", "Newer"])
        self.assertEqual(watch.describe(rows[0], config).splitlines(),
                         ["★ Globex: Software Engineer Intern (Seattle, WA, Austin, TX)", "https://simplify.jobs/p/b"])


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.feed, self.feed_status, self.sent, self.sends_allowed = [], 200, [], 1000
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.test = self
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name, "watch-state.json")
        base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.config = {**watch.DEFAULTS, "feed": base + "/feed", "ntfy_server": base, "ntfy_topic": "t"}

    def run_check(self):
        self.sent.clear()
        return watch.check(self.config, self.state, self.state.with_name('showcase.db'))

    def test_first_check_is_short_then_only_new_ones(self):
        self.feed = [listing(f"old{i}", company=f"Co {i}", date_posted=i) for i in range(40)]
        self.assertIn("40 open listings match; sent the newest 10", self.run_check())
        self.assertEqual(len(self.sent), 1)
        self.assertIn("Co 39", self.sent[0]["message"])
        self.assertEqual(self.run_check(), "no change to the list")
        self.feed = self.feed + [listing("new", company="Initech"), listing("no", title="Chef Intern")]
        self.assertEqual(self.run_check(), "1 new match sent")
        self.assertEqual(self.sent[0]["title"], "1 new internship")
        self.assertEqual(self.sent[0]["click"], "https://simplify.jobs/p/new")

    def test_new_filters_do_not_send_old_listings(self):
        self.feed = [listing("a", title="Chef Intern")]
        self.run_check()
        self.config["roles"] = ["chef"]
        self.feed = self.feed + [listing("b", title="Chef Intern", company="Diner")]
        self.run_check()
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn("Globex", self.sent[0]["message"])

    def test_closed_and_reopened_is_not_sent_again(self):
        self.feed = [listing("a")]
        self.run_check()
        self.feed = [listing("a", active=False)]
        self.run_check()
        self.feed = [listing("a")]
        self.assertEqual(self.run_check(), "nothing new that matches")

    def test_a_failed_notification_is_sent_next_time_and_the_rest_not_repeated(self):
        self.run_check()
        self.feed = [listing(f"n{i}", company=f"Co {i}!") for i in range(25)]
        self.sends_allowed = 1
        with self.assertRaises(watch.WatchError):
            self.run_check()
        first = self.sent[0]["message"]
        self.sends_allowed = 1000
        self.assertEqual(self.run_check(), "15 new matches sent")
        everything = first + "".join(m["message"] for m in self.sent)
        for i in range(25):
            self.assertEqual(everything.count(f"Co {i}!"), 1)

    def test_long_messages_stay_under_ntfys_limit(self):
        self.run_check()
        self.feed = [listing(f"n{i}", title="Software " + "é" * 300, company=f"Co {i}" + "x" * 300) for i in range(12)]
        self.run_check()
        self.assertTrue(all(len(m["message"].encode()) <= 4096 for m in self.sent))
        self.assertEqual(sum(m["message"].count("https://") for m in self.sent), 12)

    def test_says_when_checks_keep_failing_once(self):
        self.run_check()
        self.feed_status = 500
        alerts = 0
        for _ in range(watch.FAILURES_BEFORE_ALERT + 3):
            with self.assertRaises(watch.WatchError):
                self.run_check()
            alerts += len(self.sent)
        self.assertEqual(alerts, 1)

    def test_a_list_in_a_new_shape_is_an_error_not_silence(self):
        self.feed = [{"name": "?"}]
        with self.assertRaises(watch.WatchError):
            self.run_check()

    def test_an_empty_list_does_not_forget_what_was_seen(self):
        self.feed = [listing("a")]
        self.run_check()
        self.feed = []
        with self.assertRaises(watch.WatchError):
            self.run_check()
        self.feed = [listing("a"), listing("z", title="Chef Intern")]
        self.assertEqual(self.run_check(), "nothing new that matches")

    def test_leaves_out_what_you_applied_to(self):
        self.run_check()
        uid = "dd7e4a73-a780-435c-a813-3c63f5bf274f"
        store = Store(str(self.state.with_name("showcase.db")))
        for company, role, status, url in (
                ("Zillow", "Software Engineer Intern", "applied", f"https://simplify.jobs/jobs/click/{uid}"),
                ("Initech, Inc.", "Full-Stack Intern", "rejected", ""),
                ("Hooli", "Software Engineer Intern", "saved", "")):
            store.add_application({"company": company, "role": role, "status": status, "applied_on": "2026-09-01", "url": url})
        store.close()
        self.feed = [listing(uid, title="Software Development Engineer Intern", company="Zillow"),   # by id
                     listing("b", title="Full Stack Intern", company="Initech"),                      # by name
                     listing("c", company="Hooli"),                                                    # only saved
                     listing("d", title="Software Intern, Maps", company="Zillow")]                    # another job there
        self.assertEqual(self.run_check(), "2 new matches sent")
        self.assertIn("Hooli", self.sent[0]["message"])
        self.assertIn("Maps", self.sent[0]["message"])

    def test_config_file(self):
        path = self.state.with_name("watch.json")
        topic = watch.load_config(path)["ntfy_topic"]
        self.assertGreater(len(topic), 30)
        self.assertEqual(watch.load_config(path)["ntfy_topic"], topic)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        path.write_text('{"rolls": []}')
        with self.assertRaisesRegex(watch.WatchError, "rolls"):
            watch.load_config(path)


if __name__ == "__main__":
    unittest.main()
