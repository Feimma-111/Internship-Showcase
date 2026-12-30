"""SQLite storage: applications, their status history, your resume and profile,
odds checks, and settings. One file, opened per request.

Every status change is kept as an *event* with a date, so the app can tell how
long companies took to answer, which stage each application reached before it
closed, and how long one has been silent.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import backup
from .models import CONTACT_KINDS, STATUSES

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    id             INTEGER PRIMARY KEY,
    company        TEXT NOT NULL,
    role           TEXT NOT NULL,
    location       TEXT NOT NULL DEFAULT '',
    url            TEXT NOT NULL DEFAULT '',
    status         TEXT NOT NULL,
    applied_on     TEXT,                      -- YYYY-MM-DD; empty while only saved
    notes          TEXT NOT NULL DEFAULT '',
    source         TEXT NOT NULL DEFAULT 'manual',   -- manual | import
    snoozed_until  TEXT,                      -- "still hopeful": no ghost flag before this day
    followed_up_on TEXT,                      -- when you last nudged them about it
    due_at         TEXT,                      -- next deadline: YYYY-MM-DD or YYYY-MM-DDTHH:MM, local time
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id              INTEGER PRIMARY KEY,
    application_id  INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    status          TEXT NOT NULL,
    on_date         TEXT NOT NULL,
    estimated       INTEGER NOT NULL DEFAULT 0,   -- 1: real date unknown (e.g. imported)
    note            TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS events_by_app ON events(application_id, on_date);

CREATE TABLE IF NOT EXISTS resume (
    id           INTEGER PRIMARY KEY CHECK (id = 1),
    filename     TEXT NOT NULL,
    text         TEXT NOT NULL,
    parsed       TEXT NOT NULL,       -- JSON: what was read from it
    parsed_by    TEXT NOT NULL,       -- model name, or 'rules' without AI
    uploaded_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
    id          INTEGER PRIMARY KEY,
    company     TEXT NOT NULL,
    name        TEXT NOT NULL DEFAULT '',
    kind        TEXT NOT NULL DEFAULT 'other',   -- see models.CONTACT_KINDS
    on_date     TEXT,                            -- when you talked, if you remember
    note        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chats (
    id          INTEGER PRIMARY KEY,
    title       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id          INTEGER PRIMARY KEY,
    chat_id     INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    role        TEXT NOT NULL,                   -- user | assistant
    content     TEXT NOT NULL,
    model       TEXT NOT NULL DEFAULT '',
    unverified  TEXT NOT NULL DEFAULT '[]',      -- JSON: numbers in the answer that aren't in your data
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_by_chat ON chat_messages(chat_id, id);

CREATE TABLE IF NOT EXISTS analyses (
    id              INTEGER PRIMARY KEY,
    application_id  INTEGER REFERENCES applications(id) ON DELETE SET NULL,
    company         TEXT NOT NULL,
    role            TEXT NOT NULL,
    job_text        TEXT NOT NULL,
    requirements    TEXT NOT NULL,    -- JSON
    result          TEXT NOT NULL,    -- JSON: the score and its parts
    summary         TEXT,             -- JSON: the AI's write-up, if any
    model           TEXT NOT NULL,
    created_at      TEXT NOT NULL
);
"""

APP_FIELDS = ("company", "role", "location", "url", "status", "applied_on", "notes", "source", "snoozed_until",
              "followed_up_on", "due_at")

# Columns added after the first release, for databases made before them.
MIGRATIONS = [("applications", "followed_up_on", "TEXT"), ("applications", "due_at", "TEXT")]


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str) -> None:
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Waits up to 10 seconds for another request's write to finish. The
        # journal stays SQLite's default, not WAL: writes here are tiny and
        # rare, and it keeps all your data in the one file between them, so a
        # plain copy of showcase.db is always complete.
        self.db = sqlite3.connect(path, timeout=10, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        try:
            self._prepare()
        except BaseException:
            self.db.close()
            raise

    def _prepare(self) -> None:
        """Create what's missing, and bring an older database up to date."""
        self.db.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            backup.make_private(Path(self.path))
            if self._needs_upgrade():
                backup.before_upgrade(self.path)   # if this fails, so does the upgrade
        self.db.executescript(SCHEMA)
        for table, column, kind in MIGRATIONS:
            have = {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}
            if column not in have:
                with self.db:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        if not self.get_json("fixed:links"):
            # Older imports saved Simplify's "N/A" as if it were a link.
            with self.db:
                self.db.execute("UPDATE applications SET url = '' WHERE url <> '' "
                                "AND url NOT LIKE 'http://%' AND url NOT LIKE 'https://%'")
            self.set_json("fixed:links", True)

    def _needs_upgrade(self) -> bool:
        tables = {r["name"] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "applications" not in tables:
            return False   # brand new
        return "meta" not in tables or not self.get_json("fixed:links") or any(
            column not in {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}
            for table, column, _ in MIGRATIONS)

    def close(self) -> None:
        self.db.close()

    # ------------------------------------------------------------ settings
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (f"setting:{key}",)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"setting:{key}", value))

    def get_json(self, key: str) -> Optional[Any]:
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None

    def set_json(self, key: str, value: Any) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, json.dumps(value)))

    def delete_json(self, key: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM meta WHERE key = ?", (key,))

    # ------------------------------------------------------------ profile + resume
    def get_profile(self) -> Dict[str, Any]:
        return self.get_json("profile") or {}

    def save_profile(self, profile: Dict[str, Any]) -> None:
        self.set_json("profile", profile)

    def get_resume(self) -> Optional[Dict[str, Any]]:
        row = self.db.execute("SELECT * FROM resume WHERE id = 1").fetchone()
        if not row:
            return None
        out = dict(row)
        out["parsed"] = json.loads(out["parsed"])
        return out

    def save_resume(self, filename: str, text: str, parsed: Dict[str, Any], parsed_by: str) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO resume (id, filename, text, parsed, parsed_by, uploaded_at) "
                "VALUES (1, ?, ?, ?, ?, ?)",
                (filename, text, json.dumps(parsed), parsed_by, now()),
            )

    def delete_resume(self) -> None:
        with self.db:
            self.db.execute("DELETE FROM resume")

    # ------------------------------------------------------------ applications
    def _events(self, ids: Iterable[int]) -> Dict[int, List[Dict[str, Any]]]:
        ids = list(ids)
        out: Dict[int, List[Dict[str, Any]]] = {i: [] for i in ids}
        if not ids:
            return out
        marks = ",".join("?" * len(ids))
        for row in self.db.execute(
            f"SELECT * FROM events WHERE application_id IN ({marks}) ORDER BY on_date, id", ids
        ):
            event = dict(row)
            event["estimated"] = bool(event["estimated"])
            out[event.pop("application_id")].append(event)
        return out

    def list_applications(self) -> List[Dict[str, Any]]:
        rows = [dict(r) for r in self.db.execute("SELECT * FROM applications ORDER BY COALESCE(applied_on, created_at) DESC, id DESC")]
        events = self._events(r["id"] for r in rows)
        for row in rows:
            row["events"] = events[row["id"]]
        return rows

    def get_application(self, app_id: int) -> Optional[Dict[str, Any]]:
        row = self.db.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        out["events"] = self._events([app_id])[app_id]
        return out

    def add_application(self, fields: Dict[str, Any], *, status_date: Optional[str] = None,
                        estimated: bool = False) -> int:
        """Add an application and its first events. ``status_date`` is when it
        reached its current status, if that's later than the application date."""
        status = fields.get("status") or "applied"
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}")
        applied_on = fields.get("applied_on") or None
        if status != "saved" and not applied_on:
            applied_on = date.today().isoformat()
        stamp = now()
        with self.db:
            cur = self.db.execute(
                "INSERT INTO applications (company, role, location, url, status, applied_on, notes, source, "
                "snoozed_until, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    fields["company"].strip(), fields["role"].strip(), (fields.get("location") or "").strip(),
                    (fields.get("url") or "").strip(), status, applied_on, fields.get("notes") or "",
                    fields.get("source") or "manual", None, stamp, stamp,
                ),
            )
            app_id = int(cur.lastrowid)
            if applied_on:
                self._add_event(app_id, "applied", applied_on, estimated=False)
            if status not in ("saved", "applied"):
                when = status_date or date.today().isoformat()
                self._add_event(app_id, status, max(when, applied_on or when), estimated=estimated and not status_date)
        return app_id

    def _add_event(self, app_id: int, status: str, on_date: str, *, estimated: bool = False, note: str = "") -> None:
        self.db.execute(
            "INSERT INTO events (application_id, status, on_date, estimated, note) VALUES (?, ?, ?, ?, ?)",
            (app_id, status, on_date, int(estimated), note),
        )

    def update_application(self, app_id: int, fields: Dict[str, Any]) -> None:
        """Change details (not the status: use ``set_status`` for that)."""
        allowed = {k: v for k, v in fields.items() if k in APP_FIELDS and k != "status"}
        if not allowed:
            return
        sets = ", ".join(f"{k} = ?" for k in allowed)
        with self.db:
            self.db.execute(
                f"UPDATE applications SET {sets}, updated_at = ? WHERE id = ?",
                (*allowed.values(), now(), app_id),
            )
            if "applied_on" in allowed and allowed["applied_on"]:
                # Keep the 'applied' event in step with the edited date.
                self.db.execute(
                    "UPDATE events SET on_date = ? WHERE application_id = ? AND status = 'applied'",
                    (allowed["applied_on"], app_id),
                )

    def set_status(self, app_id: int, status: str, on_date: Optional[str] = None, *,
                   note: str = "", estimated: bool = False) -> None:
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}")
        app = self.get_application(app_id)
        if not app:
            raise KeyError(app_id)
        when = on_date or date.today().isoformat()
        has_applied = any(e["status"] == "applied" for e in app["events"])
        with self.db:
            applied_on = app["applied_on"]
            if status != "saved" and not has_applied:
                applied_on = applied_on or when
                self._add_event(app_id, "applied", applied_on)
            if status not in ("saved", "applied"):
                self._add_event(app_id, status, when, estimated=estimated, note=note)
            # A deadline that has passed belonged to the stage just finished; one still ahead stays.
            due_at = app["due_at"]
            if due_at and due_at[:10] < date.today().isoformat():
                due_at = None
            self.db.execute(
                "UPDATE applications SET status = ?, applied_on = ?, due_at = ?, snoozed_until = NULL, updated_at = ? "
                "WHERE id = ?",
                (status, applied_on, due_at, now(), app_id),
            )

    def restore_application(self, app_id: int, *, status: str, applied_on: Optional[str], due_at: Optional[str],
                            snoozed_until: Optional[str], event_ids: List[int]) -> None:
        """Undo a status change: put these fields back and drop the events added since."""
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}")
        keep = set(event_ids)
        with self.db:
            for event in self._events([app_id])[app_id]:
                if event["id"] not in keep:
                    self.db.execute("DELETE FROM events WHERE id = ?", (event["id"],))
            self.db.execute(
                "UPDATE applications SET status = ?, applied_on = ?, due_at = ?, snoozed_until = ?, updated_at = ? "
                "WHERE id = ?",
                (status, applied_on, due_at, snoozed_until, now(), app_id),
            )

    def delete_application(self, app_id: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM applications WHERE id = ?", (app_id,))

    def delete_event(self, app_id: int, event_id: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM events WHERE id = ? AND application_id = ?", (event_id, app_id))
            last = self.db.execute(
                "SELECT status FROM events WHERE application_id = ? ORDER BY on_date DESC, id DESC LIMIT 1", (app_id,)
            ).fetchone()
            self.db.execute(
                "UPDATE applications SET status = ?, updated_at = ? WHERE id = ?",
                (last["status"] if last else "saved", now(), app_id),
            )

    def find_application(self, company: str, role: str) -> Optional[Dict[str, Any]]:
        row = self.db.execute(
            "SELECT id FROM applications WHERE lower(trim(company)) = lower(trim(?)) "
            "AND lower(trim(role)) = lower(trim(?)) ORDER BY id DESC LIMIT 1",
            (company, role),
        ).fetchone()
        return self.get_application(row["id"]) if row else None

    # ------------------------------------------------------------ odds checks
    def add_analysis(self, record: Dict[str, Any]) -> int:
        with self.db:
            cur = self.db.execute(
                "INSERT INTO analyses (application_id, company, role, job_text, requirements, result, summary, "
                "model, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record.get("application_id"), record["company"], record["role"], record["job_text"],
                    json.dumps(record["requirements"]), json.dumps(record["result"]),
                    json.dumps(record["summary"]) if record.get("summary") is not None else None,
                    record["model"], now(),
                ),
            )
        return int(cur.lastrowid)

    def set_analysis_summary(self, analysis_id: int, summary: Dict[str, Any], model: str) -> None:
        with self.db:
            self.db.execute(
                "UPDATE analyses SET summary = ?, model = ? WHERE id = ?", (json.dumps(summary), model, analysis_id)
            )

    def _analysis(self, row: sqlite3.Row) -> Dict[str, Any]:
        out = dict(row)
        for key in ("requirements", "result", "summary"):
            out[key] = json.loads(out[key]) if out[key] else None
        return out

    def list_analyses(self) -> List[Dict[str, Any]]:
        return [self._analysis(r) for r in self.db.execute("SELECT * FROM analyses ORDER BY id DESC")]

    def get_analysis(self, analysis_id: int) -> Optional[Dict[str, Any]]:
        row = self.db.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        return self._analysis(row) if row else None

    def delete_analysis(self, analysis_id: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))

    # ------------------------------------------------------------ people you know
    def list_contacts(self) -> List[Dict[str, Any]]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM contacts ORDER BY lower(company), COALESCE(on_date, created_at) DESC, id DESC")]

    def get_contact(self, contact_id: int) -> Optional[Dict[str, Any]]:
        row = self.db.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
        return dict(row) if row else None

    def add_contact(self, fields: Dict[str, Any]) -> int:
        kind = fields.get("kind") or "other"
        if kind not in CONTACT_KINDS:
            raise ValueError(f"unknown kind {kind!r}")
        with self.db:
            cur = self.db.execute(
                "INSERT INTO contacts (company, name, kind, on_date, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (fields["company"].strip(), (fields.get("name") or "").strip(), kind, fields.get("on_date") or None,
                 (fields.get("note") or "").strip(), now()),
            )
        return int(cur.lastrowid)

    def delete_contact(self, contact_id: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))

    # ------------------------------------------------------------ chats with the AI
    def list_chats(self) -> List[Dict[str, Any]]:
        return [dict(r) for r in self.db.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM chat_messages m WHERE m.chat_id = c.id) AS messages "
            "FROM chats c ORDER BY c.updated_at DESC, c.id DESC")]

    def get_chat(self, chat_id: int) -> Optional[Dict[str, Any]]:
        row = self.db.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
        if not row:
            return None
        chat = dict(row)
        chat["messages"] = []
        for m in self.db.execute("SELECT * FROM chat_messages WHERE chat_id = ? ORDER BY id", (chat_id,)):
            message = dict(m)
            message["unverified"] = json.loads(message["unverified"])
            del message["chat_id"]
            chat["messages"].append(message)
        return chat

    def add_chat(self, title: str = "New chat") -> int:
        stamp = now()
        with self.db:
            cur = self.db.execute("INSERT INTO chats (title, created_at, updated_at) VALUES (?, ?, ?)",
                                  (title, stamp, stamp))
        return int(cur.lastrowid)

    def add_exchange(self, chat_id: int, question: str, answer: str, model: str, unverified: List[str]) -> None:
        """Save a question and its answer together, so a failed answer leaves
        no half-finished exchange behind. The first question names the chat."""
        stamp = now()
        with self.db:
            first = not self.db.execute("SELECT 1 FROM chat_messages WHERE chat_id = ? LIMIT 1", (chat_id,)).fetchone()
            self.db.execute("INSERT INTO chat_messages (chat_id, role, content, created_at) VALUES (?, 'user', ?, ?)",
                            (chat_id, question, stamp))
            self.db.execute(
                "INSERT INTO chat_messages (chat_id, role, content, model, unverified, created_at) "
                "VALUES (?, 'assistant', ?, ?, ?, ?)", (chat_id, answer, model, json.dumps(unverified), stamp))
            if first:
                title = " ".join(question.split())
                title = title if len(title) <= 60 else title[:57].rstrip() + "…"
                self.db.execute("UPDATE chats SET title = ?, updated_at = ? WHERE id = ?", (title, stamp, chat_id))
            else:
                self.db.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (stamp, chat_id))

    def delete_chat(self, chat_id: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
