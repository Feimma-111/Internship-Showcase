"""The app in its own Mac window, with no browser around it (main.py --window).

pywebview shows the website in macOS's own WebKit. Its defaults are changed
where they don't suit this app: links to other sites open in your browser
instead of replacing the app, and what the page remembers is kept between
visits. Needs requirements-mac.txt; without it main.py opens the browser.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import urllib.parse
import webbrowser
from typing import Callable, Optional

TITLE = "Internship Showcase"
SIZE = (1280, 860)
MIN_SIZE = (420, 560)
PAGE_COLORS = {"light": "#f5f6f8", "dark": "#0e1014"}   # --page in styles.css, shown until the page draws


def unavailable() -> Optional[str]:
    """Why the app can't have its own window here, or None if it can."""
    if sys.platform != "darwin":
        return "the app window is only for Macs"
    if not importlib.util.find_spec("webview"):
        return "the app window needs requirements-mac.txt, which isn't installed"
    return None


def stays_in_window(target: str, home: str) -> bool:
    """Whether a page belongs to the app. ``home`` is the app's own address."""
    if target in ("about:blank", "about:srcdoc"):
        return True
    try:
        there, here = urllib.parse.urlsplit(target), urllib.parse.urlsplit(home)
        return (there.scheme, there.hostname, there.port) == (here.scheme, here.hostname, here.port)
    except ValueError:
        return False


def open_outside(target: str) -> None:
    """Open a link in your browser or mail app. Other kinds (file:, or another
    app's own links) are ignored: a job posting has no business opening those."""
    try:
        scheme = urllib.parse.urlsplit(target).scheme
    except ValueError:      # not a real address
        return
    if scheme in ("http", "https", "mailto"):
        webbrowser.open(target)


def alert(message: str) -> None:
    """Say what went wrong. The Mac app has no Terminal to print it in, so it shows a dialog."""
    print(message, file=sys.stderr)
    if os.environ.get("SHOWCASE_APP"):
        subprocess.run(["osascript", "-e", "on run argv", "-e", f'display alert "{TITLE}" message (item 1 of argv)',
                        "-e", "end run", message], check=False, stdout=subprocess.DEVNULL)


def show(url: str, on_close: Callable[[], None]) -> None:
    """Show the app at ``url`` until its window is closed or the app is quit.
    ``on_close`` runs just before either: quitting from the menu ends the
    program there and then, without coming back here."""
    import AppKit
    import webview
    from webview.platforms import cocoa

    class Links(cocoa.BrowserView.BrowserDelegate):  # type: ignore[misc]
        def webView_decidePolicyForNavigationAction_decisionHandler_(self, view, action, decide):
            target = str(action.request().URL().absoluteString())
            stay = stays_in_window(target, url)
            decide(1 if stay else 0)     # WKNavigationActionPolicyAllow, ...Cancel
            if not stay:
                open_outside(target)

        def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, view, config, action, features):
            open_outside(str(action.request().URL().absoluteString()))   # target="_blank"
            return None

    cocoa.BrowserView.BrowserDelegate = Links
    AppKit.NSBundle.mainBundle().infoDictionary()["CFBundleName"] = TITLE   # in the menu bar, instead of "Python"
    dark = "Dark" in str(AppKit.NSApplication.sharedApplication().effectiveAppearance().name())
    webview.settings["ALLOW_FILE_URLS"] = False
    window = webview.create_window(
        TITLE, url, width=SIZE[0], height=SIZE[1], min_size=MIN_SIZE, text_select=True, zoomable=True, easy_drag=False,
        background_color=PAGE_COLORS["dark" if dark else "light"])
    window.events.closing += on_close
    webview.start(private_mode=False)    # private mode would forget the page, view and filters each time
