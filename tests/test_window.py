"""The app window (main.py --window) and installing the website as an app."""

import json
import os
import socket
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main as launcher
from showcase import api, window

from .support import local_client

ROOT = Path(launcher.__file__).parent
HOME = "http://127.0.0.1:8100"


class LinksTest(unittest.TestCase):
    def test_only_the_app_itself_stays_in_the_window(self):
        for target, stays in ((HOME + "/", True), (HOME + "/#/applications", True), ("about:blank", True),
                              ("https://simplify.jobs/tracker", False), ("http://127.0.0.1:8000/", False),
                              ("https://127.0.0.1:8100/", False), ("http://127.0.0.1:8100.example.com/", False),
                              ("http://127.0.0.1:8100@example.com/", False), ("file:///etc/hosts", False),
                              ("http://[::1/", False), ("mailto:a@example.com", False)):
            self.assertEqual(window.stays_in_window(target, HOME), stays, target)

    def test_only_web_and_mail_links_are_opened(self):
        with mock.patch.object(window.webbrowser, "open") as opened:
            for target in ("https://example.com/job", "http://example.com", "mailto:a@example.com",
                           "file:///etc/hosts", "javascript:alert(1)", "zoommtg://join", "http://[::1/"):
                window.open_outside(target)
        self.assertEqual([c.args[0] for c in opened.call_args_list],
                         ["https://example.com/job", "http://example.com", "mailto:a@example.com"])


class WindowTest(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = folder / "showcase.db"
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        for patch in (mock.patch.dict(os.environ, {"SHOWCASE_DB": str(self.db)}), mock.patch.object(window, "alert")):
            patch.start()
            self.addCleanup(patch.stop)
        (folder / "index.html").write_text("<html></html>")
        self.enterContext(mock.patch("showcase.paths.FRONTEND_DIST", folder))

    def test_opens_once_ready_and_stops_the_server_after(self):
        seen = []
        with mock.patch.object(window, "show", lambda url, stop: seen.append((url, launcher.is_running(url)))):
            self.assertEqual(launcher.run_in_window(self.url, self.port), 0)
        self.assertEqual(seen, [(self.url, True)])
        self.assertFalse(launcher.is_running(self.url))

    def test_port_taken_says_so_and_opens_nothing(self):
        with socket.socket() as other, mock.patch.object(window, "show") as show:
            other.bind(("127.0.0.1", self.port))
            other.listen()
            other.settimeout(0)
            self.assertEqual(launcher.run_in_window(self.url, self.port), 1)
        show.assert_not_called()
        self.assertIn(str(self.port), window.alert.call_args.args[0])

    def test_without_the_window_packages_it_opens_the_browser(self):
        with mock.patch.object(window, "unavailable", return_value="not installed"), \
                mock.patch.object(launcher, "is_running", return_value=True), \
                mock.patch.object(launcher.webbrowser, "open") as opened, \
                mock.patch.object(sys, "argv", ["main.py", "--window", "--port", str(self.port)]), \
                mock.patch("builtins.print"):
            launcher.main()
        opened.assert_called_once_with(self.url)

    def test_other_computers_do_not_need_the_window_packages(self):
        self.assertNotRegex((ROOT / "requirements.txt").read_text().lower(), "pywebview|pyobjc")


class MacAppTest(unittest.TestCase):
    def test_app_starts_a_program_not_a_script(self):
        """macOS gives a script's file access to the shell running it, never to the
        app, so permission to use Documents would be refused whatever you choose."""
        script = (ROOT / "deploy" / "make-mac-app.sh").read_text()
        name = script.split("<key>CFBundleExecutable</key><string>")[1].split("<")[0]
        self.assertRegex(script, rf'cc .*-o "\$APP/Contents/MacOS/{name}"')


class InstallTest(unittest.TestCase):
    public = ROOT / "frontend" / "public"

    def test_manifest_can_be_installed(self):
        m = json.loads((self.public / "manifest.webmanifest").read_text())
        self.assertEqual((m["name"], m["display"], m["start_url"], m["scope"], m["id"]),
                         ("Internship Showcase", "standalone", "/", "/", "/"))
        self.assertEqual({(i["sizes"], i["purpose"]) for i in m["icons"]},
                         {(s, p) for s in ("192x192", "512x512") for p in ("any", "maskable")})
        for icon in m["icons"]:
            png = (self.public / icon["src"].lstrip("/")).read_bytes()
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual("%dx%d" % struct.unpack(">II", png[16:24]), icon["sizes"])

    @unittest.skipUnless((api.FRONTEND_DIST / "manifest.webmanifest").is_file(), "website not built")
    def test_manifest_and_icons_are_served(self):
        client = local_client(api.app)
        for path, kind in (("/manifest.webmanifest", "application/manifest+json"), ("/icons/icon-192.png", "image/png"),
                           ("/some/page", "text/html")):
            r = client.get(path)
            self.assertEqual((r.status_code, r.headers["content-type"].split(";")[0]), (200, kind))
            self.assertEqual(r.headers["cache-control"], "no-cache")


if __name__ == "__main__":
    unittest.main()
