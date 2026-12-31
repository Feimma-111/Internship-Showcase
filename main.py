"""Start Internship Showcase: `python main.py` (add --open to open the browser,
or --window for the app's own window on a Mac).

The site is served on http://127.0.0.1:8100, on this computer only.
"""

import argparse
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

PORT = 8100
START_TIMEOUT = 30.0   # seconds to wait for the server before giving up on opening the browser


def is_running(url: str) -> bool:
    """Whether this app (not some other program on the port) answers at ``url``."""
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy
    try:
        with direct.open(f"{url}/api/meta", timeout=1) as response:
            answer = json.loads(response.read(100_000))
    except (OSError, ValueError):
        return False
    return isinstance(answer, dict) and "contact_kinds" in answer


def open_when_ready(url: str) -> None:
    """Open the browser once the server answers. Runs on a daemon thread, so if
    the server can't start, the program ends and no page opens."""
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if is_running(url):
            webbrowser.open(url)
            return
        time.sleep(0.1)


def prepare_data() -> None:
    """Upgrade an older database now, not during the first request."""
    from showcase.paths import database_path
    from showcase.store import Store

    Store(database_path()).close()


def run_in_window(url: str, port: int) -> int:
    """Serve the app and show it in its own window; closing it stops the server.
    If the app is already running, the window shows that one and leaves it running."""
    from showcase import window

    if is_running(url):
        window.show(url, lambda: None)
        return 0

    import uvicorn

    from showcase.backup import BackupError
    from showcase.paths import FRONTEND_DIST

    if not (FRONTEND_DIST / "index.html").is_file():
        window.alert("The website hasn't been built yet. Double-click Internship Showcase.command once (it builds "
                     "it), then try again.")
        return 1
    # Taking the port first means a clear answer now if another program has it.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(("127.0.0.1", port))
    except OSError as exc:
        listener.close()
        window.alert(f"Couldn't start: another program is using port {port} ({exc.strerror}).")
        return 1
    try:
        prepare_data()
    except BackupError as exc:
        listener.close()
        window.alert(f"Your data wasn't touched: {exc}")
        return 1

    server = uvicorn.Server(uvicorn.Config("showcase.api:app", log_level="warning", timeout_graceful_shutdown=2))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)

    def stop() -> None:
        server.should_exit = True
        thread.join(5)

    thread.start()
    deadline = time.monotonic() + START_TIMEOUT
    while not is_running(url):
        if not thread.is_alive() or time.monotonic() > deadline:
            stop()
            window.alert("Internship Showcase didn't start. What went wrong is in "
                         "~/Library/Logs/Internship Showcase.log (open it with Console).")
            return 1
        time.sleep(0.05)
    try:
        window.show(url, stop)
    finally:
        stop()
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Internship Showcase")
    parser.add_argument("--open", action="store_true", help="open the browser once the server is up")
    parser.add_argument("--window", action="store_true", help="show the app in its own window (Mac, needs "
                        "requirements-mac.txt); otherwise the same as --open")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    if args.window:
        from showcase import window

        reason = window.unavailable()
        if not reason:
            sys.exit(run_in_window(url, args.port))
        if os.environ.get("SHOWCASE_APP"):   # inside the Mac app, which was built for the window
            window.alert(f"Couldn't open: {reason}. Install it, or run deploy/make-mac-app.sh again.")
            sys.exit(1)
        print(f"Opening your browser instead: {reason}")
        args.open = True
    if is_running(url):
        print(f"Internship Showcase is already running at {url}")
        if args.open:
            webbrowser.open(url)
        return

    import uvicorn

    from showcase.backup import BackupError

    try:
        prepare_data()
    except BackupError as exc:
        sys.exit(f"Your data wasn't touched: {exc}")
    if args.open:
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    print(f"Starting Internship Showcase at {url}  (Ctrl-C to stop)")
    uvicorn.run("showcase.api:app", host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
