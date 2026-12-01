"""Start Internship Showcase: `python main.py` (add --open to open the browser).

The site is served on http://127.0.0.1:8100, on this computer only.
"""

import argparse
import threading
import webbrowser

PORT = 8100


def main() -> None:
    parser = argparse.ArgumentParser(description="Internship Showcase")
    parser.add_argument("--open", action="store_true", help="open the browser once the server is up")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    import uvicorn

    url = f"http://127.0.0.1:{args.port}"
    if args.open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"Internship Showcase is running at {url}  (Ctrl-C to stop)")
    uvicorn.run("showcase.api:app", host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
