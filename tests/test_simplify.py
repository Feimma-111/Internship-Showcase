"""Working with Simplify and job links: opening an application in Simplify,
importing new exports from a folder by themselves, reminders when you open
the app, and reading a posting from its link for the odds check.

Postings are served by a small web server on this computer, so nothing here
touches the internet."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Tuple
from unittest import mock

from showcase import ai, importer, postings
from showcase.api import app
from showcase.store import Store

from .support import CSV, local_client

CLICK = "https://simplify.jobs/jobs/click/dd7e4a73-a780-435c-a813-3c63f5bf274f"
SIMPLIFY_CSV = """\
Job Title,Company Name,Location,Job URL,Applied Date,Status,Status Date,Archived,Date Archived,Notes,job_type
Software Engineer Intern,Globex,Remote,{click},2026-09-01,APPLIED,2026-09-01,No,,,Internship
Data Intern,Initech,Austin TX,N/A,2026-09-03,SCREENING,2026-09-20,No,,,Internship
""".format(click=CLICK)

LONG = "You'll build services in Python and SQL with a small team, ship features weekly, and learn from mentors. " * 6


class LinksTest(unittest.TestCase):
    def test_simplify_click_link_opens_in_simplify_and_at_the_company(self):
        links = postings.simplify_links(CLICK)
        self.assertEqual(links["simplify"], "https://simplify.jobs/p/dd7e4a73-a780-435c-a813-3c63f5bf274f")
        self.assertEqual(links["posting"], CLICK)

    def test_other_links(self):
        page = "https://simplify.jobs/p/dd7e4a73-a780-435c-a813-3c63f5bf274f/Software-Engineer-Intern"
        self.assertEqual(postings.simplify_links(page), {"simplify": page, "posting": None})
        self.assertEqual(postings.simplify_links("https://jobs.lever.co/a/b"),
                         {"simplify": None, "posting": "https://jobs.lever.co/a/b"})
        self.assertEqual(postings.simplify_links("N/A"), {"simplify": None, "posting": None})
        self.assertEqual(postings.simplify_links(""), {"simplify": None, "posting": None})

    def test_import_skips_na_links(self):
        rows = importer.read_csv(SIMPLIFY_CSV)
        recs = importer.records(rows, importer.guess_mapping(rows[0]))
        self.assertEqual(recs[0]["url"], CLICK)
        self.assertEqual(recs[1]["url"], "")

    def test_old_na_links_are_cleaned_up_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "old.db")
            store = Store(path)
            store.add_application({"company": "Initech", "role": "Data Intern", "status": "applied",
                                   "applied_on": "2026-09-03", "url": "https://ok.example/1"})
            store.db.execute("UPDATE applications SET url = 'N/A'")
            store.db.execute("DELETE FROM meta WHERE key = 'fixed:links'")
            store.db.commit()
            store.close()
            store = Store(path)
            self.assertEqual(store.list_applications()[0]["url"], "")
            store.close()


class NewestExportTest(unittest.TestCase):
    def test_picks_the_newest_simplify_file(self):
        with tempfile.TemporaryDirectory() as folder:
            older = Path(folder, "Simplify_Tracked_Jobs_2026-11-01.csv")
            newer = Path(folder, "Simplify_Tracked_Jobs_2026-12-01.csv")
            other = Path(folder, "budget.csv")
            for i, p in enumerate((older, newer, other)):
                p.write_text("x")
                os.utime(p, (1_000_000 + i * 100, 1_000_000 + i * 100))
            self.assertEqual(importer.newest_export(Path(folder)), newer)
            Path(folder, "budget.csv").unlink()
            first = importer.fingerprint(newer)
            newer.write_text("changed")
            self.assertNotEqual(importer.fingerprint(newer), first)

    def test_no_export(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "notes.csv").write_text("x")
            self.assertIsNone(importer.newest_export(Path(folder)))


class ApiCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        os.environ["SHOWCASE_DB"] = os.path.join(self.dir.name, "test.db")
        self.downloads = Path(self.dir.name, "Downloads")
        self.downloads.mkdir()
        ai.forget_status()
        self.client = local_client(app)
        r = self.client.put("/api/settings", json={"ai_url": "", "ai_fallback": False,
                                                   "simplify_folder": str(self.downloads)})
        self.assertEqual(r.status_code, 200)

    def tearDown(self):
        os.environ.pop("SHOWCASE_DB", None)
        self.dir.cleanup()


class SimplifySyncTest(ApiCase):
    def save_export(self, text: str = SIMPLIFY_CSV, name: str = "Simplify_Tracked_Jobs_2026-12-01.csv") -> Path:
        path = self.downloads / name
        path.write_text(text)
        return path

    def test_settings(self):
        s = self.client.get("/api/settings").json()
        self.assertTrue(s["simplify_auto"])
        self.assertEqual(s["simplify_folder"], str(self.downloads))
        r = self.client.put("/api/settings", json={"simplify_folder": "/no/such/folder"})
        self.assertEqual(r.status_code, 400)
        s = self.client.put("/api/settings", json={"simplify_folder": ""}).json()
        self.assertEqual(s["simplify_folder"], str(Path.home() / "Downloads"))

    def test_imports_a_new_export_once(self):
        c = self.client
        self.assertFalse(c.post("/api/simplify/sync").json()["imported"])       # nothing saved yet
        self.save_export()
        first = c.post("/api/simplify/sync").json()
        self.assertTrue(first["imported"], first)
        self.assertEqual(first["last"]["result"]["added"], 2)
        self.assertEqual(first["last"]["file"], "Simplify_Tracked_Jobs_2026-12-01.csv")
        again = c.post("/api/simplify/sync").json()
        self.assertFalse(again["imported"])                                     # same file: left alone
        self.assertEqual(again["found"], "Simplify_Tracked_Jobs_2026-12-01.csv")

        apps = {a["company"]: a for a in c.get("/api/applications").json()}
        self.assertEqual(apps["Globex"]["links"]["simplify"], "https://simplify.jobs/p/dd7e4a73-a780-435c-a813-3c63f5bf274f")
        self.assertEqual(apps["Initech"]["url"], "")
        self.assertEqual(apps["Initech"]["status"], "screen")

        # A newer export: Globex moved on.
        time.sleep(1.1)
        self.save_export(SIMPLIFY_CSV.replace("APPLIED,2026-09-01", "INTERVIEWING,2026-10-01"),
                         "Simplify_Tracked_Jobs_2026-12-04.csv")
        newer = c.post("/api/simplify/sync").json()
        self.assertTrue(newer["imported"])
        self.assertEqual(newer["last"]["result"]["updated"], 1)
        self.assertEqual(newer["last"]["result"]["added"], 0)

    def test_turned_off_and_import_now(self):
        c = self.client
        self.save_export()
        c.put("/api/settings", json={"simplify_auto": False})
        self.assertFalse(c.post("/api/simplify/sync").json()["imported"])
        self.assertEqual(c.get("/api/applications").json(), [])
        self.assertTrue(c.post("/api/simplify/sync?force=true").json()["imported"])
        self.assertTrue(c.post("/api/simplify/sync?force=true").json()["imported"])  # again, on request
        self.assertEqual(len(c.get("/api/applications").json()), 2)               # never duplicated

    def test_problems_are_reported(self):
        c = self.client
        self.save_export("just,some\nother,file\n")
        r = c.post("/api/simplify/sync").json()
        self.assertFalse(r["imported"])
        self.assertIn("no company or role column", r["error"])
        with mock.patch.object(importer, "newest_export", side_effect=PermissionError()):
            r = c.post("/api/simplify/sync").json()
            self.assertIn("isn't allowed to read", c.get("/api/simplify").json()["error"])
        self.assertIn("isn't allowed to read", r["error"])

    def test_any_simplify_style_file_name(self):
        self.save_export(CSV, "simplify-export.csv")
        rows = importer.read_csv(CSV)
        valid = [r for r in importer.records(rows, importer.guess_mapping(rows[0])) if not r["problem"]]
        self.assertEqual(self.client.post("/api/simplify/sync").json()["last"]["result"]["added"], len(valid))


class RemindersTest(ApiCase):
    def add(self, company: str, days_ago: int) -> int:
        applied = (date.today() - timedelta(days=days_ago)).isoformat()
        return self.client.post("/api/applications", json={"company": company, "role": "SWE Intern",
                                                           "applied_on": applied}).json()["id"]

    def test_due_items_until_seen(self):
        c = self.client
        gone = self.add("Globex", 90)       # long silence: let it go
        self.add("Initech", 3)              # too early to say anything
        items = c.get("/api/reminders").json()["items"]
        self.assertEqual([(i["company"], i["action"]) for i in items], [("Globex", "let_go")])
        self.assertEqual(items[0]["key"], f"{gone}:let_go")
        self.assertIn("90 days", items[0]["why"])

        c.post("/api/reminders/seen", json={"keys": [items[0]["key"]]})
        self.assertEqual(c.get("/api/reminders").json()["items"], [])
        self.assertEqual(c.get("/api/reminders").json()["total"], 1)

        # New advice is a new reminder: knowing someone there turns it into "reapply".
        c.post("/api/contacts", json={"company": "Globex", "kind": "referral", "name": "Sam Lee"})
        items = c.get("/api/reminders").json()["items"]
        self.assertEqual([(i["company"], i["action"]) for i in items], [("Globex", "reapply")])

    def test_follow_ups_come_first(self):
        c = self.client
        self.add("Globex", 90)
        follow = self.add("Initech", 40)
        c.post("/api/contacts", json={"company": "Initech", "kind": "coffee_chat"})
        items = c.get("/api/reminders").json()["items"]
        self.assertEqual(items[0]["id"], follow)
        self.assertEqual(items[0]["action"], "follow_up")

    def test_seen_list_forgets_what_is_no_longer_due(self):
        c = self.client
        gone = self.add("Globex", 90)
        c.post("/api/reminders/seen", json={"keys": [f"{gone}:let_go", "999:follow_up"]})
        self.assertEqual(c.post("/api/reminders/seen", json={"keys": []}).json()["seen"], 1)


# ------------------------------------------------------------------ reading postings

class _Pages(BaseHTTPRequestHandler):
    pages: Dict[str, Tuple[int, str, str]] = {}

    def do_GET(self):  # noqa: N802
        status, kind, body = self.pages.get(self.path, (404, "text/html", "missing"))
        if status in (301, 302):
            self.send_response(status)
            self.send_header("Location", body)
            self.end_headers()
            return
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class PostingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Pages)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        posting = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Data Intern",
                   "hiringOrganization": {"@type": "Organization", "name": "Globex"},
                   "description": f"<p>About the role</p><ul><li>Python</li><li>SQL</li></ul><p>{LONG}</p>"}
        _Pages.pages = {
            "/structured": (200, "text/html; charset=utf-8",
                            f'<html><head><title>Careers</title><script type="application/ld+json">{json.dumps(posting)}'
                            f'</script></head><body><div id="app"></div></body></html>'),
            "/plain": (200, "text/html", f"<html><head><title>SWE Intern | Initech</title><script>var x = 1;</script>"
                                         f"</head><body><nav>Home Jobs</nav><main><h1>SWE Intern</h1><p>{LONG}</p>"
                                         f"</main><footer>© Initech</footer></body></html>"),
            "/moved": (302, "", "/plain"),
            "/empty": (200, "text/html", "<html><body><div id='root'></div><script>load()</script></body></html>"),
            "/closed": (410, "text/html", "gone"),
        }

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        patcher = mock.patch.object(postings, "ALLOW_PRIVATE", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reads_the_posting_data_a_page_embeds(self):
        r = postings.fetch(self.base + "/structured")
        self.assertEqual((r["title"], r["company"], r["source"]), ("Data Intern", "Globex", "the page"))
        self.assertIn("About the role\n- Python\n- SQL", r["text"])

    def test_reads_visible_text_and_follows_redirects(self):
        r = postings.fetch(self.base + "/moved")
        self.assertEqual(r["title"], "SWE Intern | Initech")
        self.assertTrue(r["text"].startswith("SWE Intern\nYou'll build services"))
        self.assertNotIn("Home Jobs", r["text"])
        self.assertNotIn("var x", r["text"])
        self.assertTrue(r["url"].endswith("/plain"))

    def test_explains_what_went_wrong(self):
        for path, words in (("/empty", "paste the description"), ("/closed", "probably closed"),
                            ("/missing", "probably closed")):
            with self.assertRaises(postings.PostingError) as caught:
                postings.fetch(self.base + path)
            self.assertIn(words, str(caught.exception))
        with self.assertRaises(postings.PostingError):
            postings.fetch("file:///etc/passwd")

    def test_never_fetches_this_computer_or_the_home_network(self):
        with mock.patch.object(postings, "ALLOW_PRIVATE", False):
            for url in (self.base + "/plain", "http://192.168.1.1/job", "http://[::1]/job", "http://10.0.0.5/x"):
                with self.assertRaises(postings.PostingError) as caught:
                    postings.fetch(url)
                self.assertIn("only public job pages", str(caught.exception))

    def test_which_addresses_are_public(self):
        for address in ("::ffff:127.0.0.1", "::ffff:10.0.0.1", "169.254.169.254", "100.64.0.1", "224.0.0.1", "ff02::1",
                        "ff0e::1", "0.0.0.0", "fe80::1%en0", "fd00::1", "fec0::1", "64:ff9b::7f00:1", "2002:7f00:1::"):
            self.assertFalse(postings.is_public(address), address)
        for address in ("8.8.8.8", "2606:4700::1111", "::ffff:8.8.8.8", "64:ff9b::808:808"):
            self.assertTrue(postings.is_public(address), address)

    def test_a_private_address_is_refused_before_connecting(self):
        with mock.patch.object(postings, "ALLOW_PRIVATE", False), \
                mock.patch.object(postings.socket, "create_connection") as connect:
            for host in ("[::ffff:127.0.0.1]", "169.254.169.254", "100.64.0.1", "224.0.0.1"):
                for scheme in ("http", "https"):
                    with self.assertRaises(postings.PostingError) as caught:
                        postings.fetch(f"{scheme}://{host}/latest/meta-data")
                    self.assertIn("only public job pages", str(caught.exception))
        connect.assert_not_called()

    def test_connects_to_the_address_it_checked(self):
        # A name that answers with a public address first and a private one after.
        answers = [[(2, 1, 6, "", ("93.184.216.34", 80))], [(2, 1, 6, "", ("127.0.0.1", 80))]]
        with mock.patch.object(postings, "ALLOW_PRIVATE", False), \
                mock.patch.object(postings.socket, "getaddrinfo", side_effect=answers) as lookup, \
                mock.patch.object(postings.socket, "create_connection", side_effect=OSError("offline")) as connect:
            with self.assertRaises(postings.PostingError):
                postings.fetch("http://rebind.example/job")
        self.assertEqual(lookup.call_count, 1)
        self.assertEqual([c.args[0] for c in connect.call_args_list], [("93.184.216.34", 80)])

    def test_redirects_are_checked_too(self):
        real = postings.is_public
        _Pages.pages["/inside"] = (302, "", "http://169.254.169.254/latest/meta-data")
        _Pages.pages["/file"] = (302, "", "file:///etc/passwd")
        _Pages.pages["/ftp"] = (302, "", "ftp://example.com/x")
        _Pages.pages["/loop"] = (302, "", "/loop")
        # The test server itself counts as public here, and nothing else private does.
        with mock.patch.object(postings, "ALLOW_PRIVATE", False), \
                mock.patch.object(postings, "is_public", side_effect=lambda a: a == "127.0.0.1" or real(a)):
            for path, words in (("/inside", "only public job pages"), ("/file", "couldn't|web link|error 302"),
                                ("/ftp", "web link"), ("/loop", "error 302")):
                with self.assertRaises(postings.PostingError) as caught:
                    postings.fetch(self.base + path)
                self.assertRegex(str(caught.exception), words)

    def test_download_limit_does_not_trust_the_stated_length(self):
        class Endless(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.send_response(200)
                self.end_headers()              # no Content-Length
                try:
                    while True:
                        self.wfile.write(b"x" * 65536)
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Endless)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.object(postings, "MAX_BYTES", 200_000), self.assertRaises(postings.PostingError) as caught:
            postings.fetch(f"http://127.0.0.1:{server.server_address[1]}/")
        self.assertIn("too large", str(caught.exception))

    def test_malformed_links_are_explained(self):
        for url in ("http://example.com:99999/", "http://[::1/", "http://exa mple.com/a b"):
            with self.assertRaises(postings.PostingError):
                postings.fetch(url)
        # One saved on an application mustn't stop the list from loading.
        self.assertEqual(postings.simplify_links("http://[::1/"), {"simplify": None, "posting": None})

    def test_hiring_systems_use_their_apis(self):
        calls = []

        def answer(url):
            calls.append(url)
            if "greenhouse" in url:
                return {"title": "SWE Intern", "company_name": "Roblox", "content": "&lt;p&gt;" + LONG + "&lt;/p&gt;"}
            if "lever" in url:
                return {"text": "Android Intern", "descriptionPlain": LONG,
                        "lists": [{"text": "Requirements", "content": "<li>Kotlin</li>"}]}
            return {"jobs": [{"id": "abc-123", "title": "ML Intern", "descriptionPlain": LONG}]}

        with mock.patch.object(postings, "_get_json", side_effect=answer):
            gh = postings.fetch("https://careers.roblox.com/jobs/8386080?gh_jid=8386080&gh_src=Simplify")
            board = postings.fetch("https://job-boards.greenhouse.io/acme/jobs/42")
            lever = postings.fetch("https://jobs.lever.co/tinder/1f2e/apply")
            ashby = postings.fetch("https://jobs.ashbyhq.com/zuru/abc-123")
        self.assertEqual(calls[:2], ["https://boards-api.greenhouse.io/v1/boards/roblox/jobs/8386080",
                                     "https://boards-api.greenhouse.io/v1/boards/acme/jobs/42"])
        self.assertEqual((gh["source"], gh["company"], board["source"]), ("Greenhouse", "Roblox", "Greenhouse"))
        self.assertIn("Requirements\n- Kotlin", lever["text"])
        self.assertEqual((ashby["source"], ashby["title"]), ("Ashby", "ML Intern"))

    def test_workday_says_to_paste(self):
        with mock.patch.object(postings, "_get_json", side_effect=postings.PostingError("403")):
            with self.assertRaises(postings.PostingError) as caught:
                postings.fetch("https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Seattle/Intern_R1")
        self.assertIn("Workday", str(caught.exception))

    def test_api(self):
        client = local_client(app)
        r = client.post("/api/odds/fetch", json={"url": self.base + "/structured"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["company"], "Globex")
        r = client.post("/api/odds/fetch", json={"url": "not a link at all"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("web link", r.json()["detail"])


if __name__ == "__main__":
    unittest.main()
