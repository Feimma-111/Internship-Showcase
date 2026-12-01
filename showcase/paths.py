"""Where the app keeps its files.

Your data lives in the operating system's per-user application-data folder,
outside the project, so deleting or re-cloning the project can't touch it:

    macOS     ~/Library/Application Support/Internship Showcase/showcase.db
    Linux     ~/.local/share/internship-showcase/showcase.db
    Windows   %APPDATA%\\Internship Showcase\\showcase.db

Set $SHOWCASE_DB to use a different file.
"""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


def default_data_dir() -> Path:
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Internship Showcase"
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "Internship Showcase"
    return Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "internship-showcase"


def database_path() -> str:
    return os.environ.get("SHOWCASE_DB", str(default_data_dir() / "showcase.db"))
