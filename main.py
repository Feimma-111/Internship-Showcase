"""Start Internship Showcase: `python main.py` (add --open to open the browser).

The site is served on http://127.0.0.1:8100, on this computer only.
"""

import argparse
import json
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Internship Showcase")
    parser.add_argument("--open", action="store_true", help="open the browser once the server is up")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    if is_running(url):
        print(f"Internship Showcase is already running at {url}")
        if args.open:
            webbrowser.open(url)
        return

    import uvicorn

    from showcase.backup import BackupError
    from showcase.paths import database_path
    from showcase.store import Store

    try:
        Store(database_path()).close()   # upgrade an older database now, not during the first request
    except BackupError as exc:
        sys.exit(f"Your data wasn't touched: {exc}")
    if args.open:
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    print(f"Starting Internship Showcase at {url}  (Ctrl-C to stop)")
    uvicorn.run("showcase.api:app", host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
