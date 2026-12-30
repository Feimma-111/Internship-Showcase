"""Keeping your data safe: backups, file permissions, requests from other
websites, and files built to use up memory."""

import contextlib
import io
import os
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import main as launcher
from showcase import ai, api, backup, resume
from showcase.store import Store

from .support import RESUME, local_client

POSIX = os.name == "posix"


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


class TempDatabase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = os.path.join(folder.name, "showcase.db")
        self.addCleanup(backup._last_daily.pop, self.db, None)

    def add(self, company="Globex"):
        store = Store(self.db)
        try:
            store.add_application({"company": company, "role": "Intern"})
        finally:
            store.close()

    def companies(self, path=None):
        db = sqlite3.connect(path or self.db)
        try:
            return [r[0] for r in db.execute("SELECT company FROM applications ORDER BY id")]
        finally:
            db.close()

    def make_old(self):
        """The database as the first release left it: no due_at or followed_up_on."""
        self.add()
        db = sqlite3.connect(self.db)
        db.execute("ALTER TABLE applications DROP COLUMN due_at")
        db.execute("ALTER TABLE applications DROP COLUMN followed_up_on")
        db.commit()
        db.close()


class BackupTest(TempDatabase):
    def test_daily_backup_once_a_day(self):
        backup.daily(self.db, date(2026, 12, 1))
        self.assertEqual(backup.list_backups(self.db), [])      # nothing to copy yet
        self.add()
        backup.daily(self.db, date(2026, 12, 1))
        self.add("Initech")
        backup.daily(self.db, date(2026, 12, 1))
        [only] = backup.list_backups(self.db)
        self.assertEqual(only.name, "showcase-daily-2026-12-01.db")
        self.assertEqual(self.companies(only), ["Globex"])
        backup.daily(self.db, date(2026, 12, 2))
        self.assertEqual(self.companies(backup.list_backups(self.db)[-1]), ["Globex", "Initech"])
        self.assertEqual([p.suffix for p in backup.folder_for(self.db).iterdir()], [".db", ".db"])   # no leftovers

    def test_old_copies_are_dropped_by_kind(self):
        self.add()
        other = backup.folder_for(self.db) / "notes.txt"
        backup.create(self.db, "manual", "2020-01-01")
        other.write_text("mine")
        for i in range(33):
            backup.daily(self.db, date(2026, 1, 1) + timedelta(days=i))
        for i in range(12):
            backup.create(self.db, "upgrade", f"2026-02-{i + 1:02}")
        days = backup.list_backups(self.db, "daily")
        self.assertEqual((len(days), days[0].name), (30, "showcase-daily-2026-01-04.db"))
        self.assertEqual(len(backup.list_backups(self.db, "upgrade")), 10)
        self.assertEqual(len(backup.list_backups(self.db, "manual")), 1)
        self.assertTrue(other.exists())

    def test_backup_before_an_upgrade(self):
        self.make_old()
        Store(self.db).close()
        [copy] = backup.list_backups(self.db, "upgrade")

        def columns(path):
            with contextlib.closing(sqlite3.connect(path)) as db:
                return {r[1] for r in db.execute("PRAGMA table_info(applications)")}

        self.assertNotIn("due_at", columns(copy))               # as it was before
        self.assertIn("due_at", columns(self.db))
        self.assertEqual(self.companies(), ["Globex"])
        Store(self.db).close()
        self.assertEqual(len(backup.list_backups(self.db)), 1)  # already up to date: no more copies

    def test_no_upgrade_without_a_backup(self):
        self.make_old()
        before = Path(self.db).read_bytes()
        with mock.patch.object(backup, "check", side_effect=backup.BackupError("damaged")):
            with self.assertRaises(backup.BackupError):
                Store(self.db)
        self.assertEqual(Path(self.db).read_bytes(), before)
        self.assertEqual(list(backup.folder_for(self.db).iterdir()), [])

    def test_a_new_database_needs_no_backup(self):
        Store(self.db).close()
        self.assertFalse(backup.folder_for(self.db).exists())

    def test_damaged_copy_is_noticed(self):
        self.add()
        with mock.patch.object(backup, "_last_daily", {}):
            data = bytearray(Path(self.db).read_bytes())
            data[4096:12288] = os.urandom(8192)
            Path(self.db).write_bytes(data)
            with contextlib.redirect_stderr(io.StringIO()) as said:
                backup.daily(self.db, date(2026, 12, 1))        # reported, not raised
        self.assertIn("backup failed", said.getvalue())
        self.assertEqual(backup.list_backups(self.db), [])

    def test_restore_puts_data_back_and_keeps_what_was_there(self):
        self.add()
        saved = backup.create(self.db, "manual", "2026-01-01")
        self.add("Initech")
        previous = backup.restore(self.db, saved)
        self.assertEqual(self.companies(), ["Globex"])
        self.assertEqual(self.companies(previous), ["Globex", "Initech"])
        junk = Path(self.db).with_name("junk.db")
        junk.write_text("not a database, just some text that is long enough")
        with self.assertRaises(backup.BackupError):
            backup.restore(self.db, junk)
        self.assertEqual(self.companies(), ["Globex"])

    def test_command_line(self):
        self.add()
        with mock.patch.dict(os.environ, SHOWCASE_DB=self.db), contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(backup.main([]), 0)
            self.assertEqual(backup.main(["--restore", str(backup.list_backups(self.db)[0])]), 0)
            self.assertEqual(backup.main(["--restore", "/nowhere.db"]), 1)
        self.assertIn("Restored", out.getvalue())

    @unittest.skipUnless(POSIX, "POSIX permissions")
    def test_only_you_can_read_the_files(self):
        self.add()
        os.chmod(self.db, 0o644)
        Store(self.db).close()                                  # an existing file is tightened
        copy = backup.create(self.db, "manual", "2026-01-01")
        self.assertEqual((mode(self.db), mode(copy), mode(copy.parent)), (0o600, 0o600, 0o700))

    def test_writes_at_the_same_time_all_land(self):
        Store(self.db).close()
        errors = []

        def work(n):
            try:
                for i in range(10):
                    self.add(f"{n}-{i}")
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        self.assertEqual(len(self.companies()), 80)


class RequestsTest(TempDatabase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, SHOWCASE_DB=self.db)
        patcher.start()
        self.addCleanup(patcher.stop)
        ai.forget_status()
        self.c = local_client(api.app)
        self.new = {"company": "Globex", "role": "Intern"}

    def test_the_app_and_the_dev_site_can_write(self):
        for headers in ({}, {"Sec-Fetch-Site": "same-origin"},
                        {"Origin": "http://127.0.0.1:8100", "Sec-Fetch-Site": "same-origin"},
                        {"Origin": "http://localhost:8100", "Host": "localhost:8100"},
                        {"Origin": "http://127.0.0.1:5174", "Sec-Fetch-Site": "same-origin"},
                        {"Origin": "http://localhost:5174"}):
            self.assertEqual(self.c.post("/api/applications", json=self.new, headers=headers).status_code, 200, headers)

    def test_other_websites_cannot_write(self):
        for headers in ({"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}, {"Origin": "null"},
                        {"Origin": "http://evil.example"}, {"Origin": ""}, {"Origin": "https://127.0.0.1:8100"},
                        {"Origin": "http://localhost:3000", "Sec-Fetch-Site": "same-site"},
                        {"Origin": "http://127.0.0.1:8100.evil.example"},
                        {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}):
            for method, path, body in (("POST", "/api/applications", self.new), ("DELETE", "/api/resume", None),
                                       ("PUT", "/api/settings", {"ai_url": "http://evil.example"}),
                                       ("PATCH", "/api/applications/1", {"notes": "x"}),
                                       ("POST", "/api/simplify/sync", None),
                                       ("POST", "/api/odds/fetch", {"url": "http://example.com/job"})):
                r = self.c.request(method, path, json=body, headers=headers)
                self.assertEqual(r.status_code, 403, (method, path, headers))
        self.assertFalse(Path(self.db).exists())                # nothing ran at all

    def test_another_name_for_this_computer_is_refused(self):
        for host in ("evil.example", "evil.example:8100", "127.0.0.1.evil.example", "", "192.168.1.5:8100"):
            self.assertEqual(self.c.get("/api/resume", headers={"Host": host}).status_code, 403, host)

    def test_no_permission_for_other_sites_to_read(self):
        r = self.c.get("/api/meta", headers={"Origin": "https://evil.example"})
        self.assertNotIn("access-control-allow-origin", r.headers)

    def test_using_the_app_makes_a_daily_backup(self):
        self.add()
        self.c.get("/api/applications")
        self.assertEqual(len(backup.list_backups(self.db, "daily")), 1)

    @unittest.skipUnless(api.FRONTEND_DIST.is_dir(), "the website isn't built")
    def test_only_the_website_folder_is_served(self):
        for path in ("/..%2f..%2fmain.py", "/%2e%2e/%2e%2e/main.py", "/assets/..%2f..%2f..%2fmain.py", "/a%00b",
                     "/assets/a%00b", "//etc/passwd", "/%2fetc%2fpasswd"):
            r = self.c.get(path)
            self.assertIn(r.status_code, (200, 404), path)
            self.assertNotIn("argparse", r.text)
            self.assertNotIn("root:", r.text)

    def test_blocked_downloads_folder_is_explained(self):
        with mock.patch.object(Path, "iterdir", side_effect=PermissionError(1, "Operation not permitted")):
            r = self.c.post("/api/simplify/sync?force=true")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Files and Folders", r.json()["error"])

    def test_oversized_resume_is_refused_without_keeping_it(self):
        sent = (b"x" * 1_000_000 for _ in range(20))
        with mock.patch.object(resume, "extract_text", wraps=resume.extract_text) as read:
            r = self.c.post("/api/resume?filename=a.txt&use_ai=false", content=sent)
        self.assertEqual(r.status_code, 400)
        self.assertIn("over 5 MB", r.json()["detail"])
        self.assertEqual(len(read.call_args.args[1]), resume.MAX_BYTES + 1)


def docx(*parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in parts:
            zf.writestr(name, data)
    return out.getvalue()


class ResumeFilesTest(unittest.TestCase):
    NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def test_word_file_still_reads(self):
        body = "".join(f"<w:p><w:r><w:t>{line.replace('&', '&amp;')}</w:t></w:r></w:p>" for line in RESUME.split("\n"))
        text = resume.extract_text("r.docx", docx(("word/document.xml", f"<w:document {self.NS}>{body}</w:document>")))
        self.assertIn("State Tech University", text)

    def test_word_file_built_to_fill_memory(self):
        bomb = docx(("word/document.xml", b"<a>" + b" " * (resume.MAX_DOCX_XML + 1) + b"</a>"))
        self.assertLess(len(bomb), 50_000)
        with self.assertRaisesRegex(resume.ResumeError, "far larger inside"):
            resume.extract_text("r.docx", bomb)
        crowd = docx(*((f"{i}.xml", b"") for i in range(resume.MAX_DOCX_FILES + 1)))
        with self.assertRaisesRegex(resume.ResumeError, "far more inside"):
            resume.extract_text("r.docx", crowd)

    def test_broken_files_are_explained(self):
        for name, data in (("r.docx", docx(("word/document.xml", b"<a>"))), ("r.docx", docx(("other.xml", b""))),
                           ("r.docx", b"PK\x03\x04 broken"), ("r.pdf", b"%PDF-1.4\n" + b"junk" * 100)):
            with self.assertRaises(resume.ResumeError):
                resume.extract_text(name, data)


class LauncherTest(TempDatabase):
    def serve(self, body):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def test_only_this_app_counts_as_running(self):
        for body, ours in ((b'{"contact_kinds": []}', True), (b"<html>hi</html>", False), (b'{"ok": 1}', False),
                           (b'["contact_kinds"]', False)):
            self.assertEqual(launcher.is_running(f"http://127.0.0.1:{self.serve(body)}"), ours, body)

    def test_starts_and_opens_only_once_ready(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {**os.environ, "SHOWCASE_DB": self.db}
        server = subprocess.Popen([sys.executable, "main.py", "--port", str(port)], env=env, cwd=Path(launcher.__file__).parent,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            with mock.patch.object(launcher.webbrowser, "open") as opened:
                launcher.open_when_ready(f"http://127.0.0.1:{port}")
            opened.assert_called_once()
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/applications", timeout=5).close()
        finally:
            server.terminate()
            server.wait(10)

    def test_port_taken_by_something_else_fails_without_opening(self):
        port = self.serve(b"<html>another app</html>")
        code = ("import sys, webbrowser, main; webbrowser.open = lambda u: print('OPENED'); "
                f"sys.argv = ['main.py', '--open', '--port', '{port}']; main.main()")
        r = subprocess.run([sys.executable, "-c", code], env={**os.environ, "SHOWCASE_DB": self.db}, timeout=30,
                           cwd=Path(launcher.__file__).parent, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("OPENED", r.stdout)


if __name__ == "__main__":
    unittest.main()
