"""The web API, and the website itself (frontend/dist) when it's been built.

Run with `python main.py` (see README). Everything is served on 127.0.0.1 only.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai, backup, chat, importer, insights, odds, postings, resume
from .models import CONTACT_KINDS, LABELS, STATUSES, parse_date
from .paths import FRONTEND_DIST, database_path
from .store import Store

app = FastAPI(title="Internship Showcase")

LOCAL_HOSTS = {"127.0.0.1", "localhost"}
DEV_ORIGINS = {"http://127.0.0.1:5174", "http://localhost:5174"}   # `npm run dev`, see frontend/vite.config.ts


def refusal(method: str, host: str, origin: Optional[str], fetch_site: Optional[str]) -> Optional[str]:
    """Why a request isn't from this app's own page, or None if it may go ahead.

    There's no sign-in, so without this any website open in your browser could
    send requests here. A page on another site always carries its own Origin,
    which it can't change. The Host check stops a site from pointing its own
    name at this computer to look like the same site (DNS rebinding).
    Programs like curl send neither Origin nor Sec-Fetch-Site and are allowed."""
    if host.lower().partition(":")[0] not in LOCAL_HOSTS:
        return "open the app at its own address, http://127.0.0.1:8100"
    if method in ("GET", "HEAD", "OPTIONS"):
        return None        # these change nothing, and the browser keeps the answers from other sites
    if origin is not None:
        allowed = origin.lower() == f"http://{host.lower()}" or origin.lower() in DEV_ORIGINS
    else:
        allowed = fetch_site in (None, "same-origin", "none")
    return None if allowed else "changes can only be made from the app itself"


class LocalOnly:
    """Turns away requests made by other websites, before any endpoint runs."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            headers = Request(scope).headers
            reason = refusal(scope["method"], headers.get("host", ""), headers.get("origin"),
                             headers.get("sec-fetch-site"))
            if reason:
                await JSONResponse({"detail": reason}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


app.add_middleware(LocalOnly)


def get_store() -> Iterator[Store]:
    backup.daily(database_path())
    store = Store(database_path())
    try:
        yield store
    finally:
        store.close()


def today() -> date:
    return date.today()


# ------------------------------------------------------------------ settings

DEFAULTS = {"ai_url": ai.LOCAL_URL, "ai_model": "", "ai_fallback": "1", "ghost_days": "30", "stall_days": "21",
            "theme": "system", "simplify_auto": "1", "simplify_folder": ""}


def settings_of(store: Store) -> Dict[str, Any]:
    raw = {k: store.get_setting(k, v) for k, v in DEFAULTS.items()}
    return {
        "ai_url": raw["ai_url"],
        "ai_model": raw["ai_model"],
        "ai_fallback": raw["ai_fallback"] == "1",
        "ghost_days": int(raw["ghost_days"]),
        "stall_days": int(raw["stall_days"]),
        "theme": raw["theme"],
        "simplify_auto": raw["simplify_auto"] == "1",
        "simplify_folder": raw["simplify_folder"] or str(importer.default_folder()),
        "data_file": store.path,   # shown on the Settings page; can't be changed from the app
    }


class SettingsIn(BaseModel):
    ai_url: Optional[str] = Field(None, description="Ollama address; '' turns the AI off")
    ai_model: Optional[str] = None
    ai_fallback: Optional[bool] = None
    ghost_days: Optional[int] = Field(None, ge=7, le=180)
    stall_days: Optional[int] = Field(None, ge=7, le=120)
    theme: Optional[str] = Field(None, pattern="^(system|light|dark)$")
    simplify_auto: Optional[bool] = None
    simplify_folder: Optional[str] = Field(None, max_length=1000, description="'' means your Downloads folder")


@app.get("/api/settings")
def get_settings(store: Store = Depends(get_store)) -> Dict[str, Any]:
    return settings_of(store)


@app.put("/api/settings")
def put_settings(body: SettingsIn, store: Store = Depends(get_store)) -> Dict[str, Any]:
    if body.ai_url is not None:
        try:
            store.set_setting("ai_url", ai.normalize_url(body.ai_url) if body.ai_url.strip() else "")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        ai.forget_status()
    if body.ai_model is not None:
        store.set_setting("ai_model", body.ai_model)
    if body.ai_fallback is not None:
        store.set_setting("ai_fallback", "1" if body.ai_fallback else "0")
        ai.forget_status()
    if body.simplify_auto is not None:
        store.set_setting("simplify_auto", "1" if body.simplify_auto else "0")
    if body.simplify_folder is not None:
        folder = body.simplify_folder.strip()
        if folder and not Path(folder).expanduser().is_dir():
            raise HTTPException(400, f"there's no folder at {folder}")
        store.set_setting("simplify_folder", str(Path(folder).expanduser()) if folder else "")
    for key in ("ghost_days", "stall_days", "theme"):
        value = getattr(body, key)
        if value is not None:
            store.set_setting(key, str(value))
    return settings_of(store)


def connection(store: Store, *, fresh: bool = False) -> ai.Connection:
    s = settings_of(store)
    return ai.connect(s["ai_url"], s["ai_model"], s["ai_fallback"], fresh=fresh)


def try_connection(store: Store) -> Optional[ai.Connection]:
    try:
        return connection(store)
    except ai.AIUnavailable:
        return None


@app.get("/api/ai/status")
def ai_status(fresh: bool = False, store: Store = Depends(get_store)) -> Dict[str, Any]:
    s = settings_of(store)
    try:
        conn = connection(store, fresh=fresh)
        models = conn.client.models()
    except ai.AIError as exc:
        return {"on": False, "reason": str(exc), "configured_url": s["ai_url"]}
    return {"on": True, "url": conn.url, "model": conn.model, "models": models, "fallback": conn.fallback,
            "configured_url": s["ai_url"]}


# ------------------------------------------------------------------ applications

def enrich(app_row: Dict[str, Any], s: Dict[str, Any], day: date) -> Dict[str, Any]:
    top = insights.furthest(app_row)
    return {
        **app_row,
        "status_label": LABELS[app_row["status"]],
        "furthest": top,
        "furthest_label": LABELS[top],
        "last_activity": insights.last_activity(app_row),
        "ghost": insights.ghost_state(app_row, day, s["ghost_days"], s["stall_days"]),
        "family": insights.role_family(app_row["role"]),
        "links": postings.simplify_links(app_row.get("url") or ""),
    }


class ApplicationIn(BaseModel):
    company: str = Field(..., min_length=1, max_length=200)
    role: str = Field(..., min_length=1, max_length=200)
    status: str = "applied"
    applied_on: Optional[str] = None
    location: str = ""
    url: str = ""
    notes: str = ""


class ApplicationPatch(BaseModel):
    company: Optional[str] = Field(None, min_length=1, max_length=200)
    role: Optional[str] = Field(None, min_length=1, max_length=200)
    applied_on: Optional[str] = None
    location: Optional[str] = None
    url: Optional[str] = None
    notes: Optional[str] = None
    due_at: Optional[str] = None


class RestoreIn(BaseModel):
    """An application as it was before a status change, for Undo."""
    status: str
    applied_on: Optional[str] = None
    due_at: Optional[str] = None
    snoozed_until: Optional[str] = None
    event_ids: List[int]


class StatusIn(BaseModel):
    status: str
    on_date: Optional[str] = None
    note: str = ""


def _iso(value: Optional[str], field: str) -> Optional[str]:
    if not value:
        return None
    parsed = parse_date(value)
    if not parsed:
        raise HTTPException(400, f"{field}: use a date like 2026-09-14")
    if parsed > today():
        raise HTTPException(400, f"{field} can't be in the future")
    return parsed.isoformat()


def _due(value: Optional[str]) -> Optional[str]:
    """A deadline: a day, or a day and a time ("2026-10-02T17:00")."""
    if not value:
        return None
    for shape in ("%Y-%m-%d", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(value, shape).strftime(shape)
        except ValueError:
            continue
    raise HTTPException(400, "Deadline: use a date like 2026-10-02, with a time if there is one")


@app.get("/api/applications")
def list_applications(store: Store = Depends(get_store)) -> List[Dict[str, Any]]:
    s, day = settings_of(store), today()
    return [enrich(a, s, day) for a in store.list_applications()]


@app.post("/api/applications")
def add_application(body: ApplicationIn, store: Store = Depends(get_store)) -> Dict[str, Any]:
    if body.status not in STATUSES:
        raise HTTPException(400, "unknown status")
    fields = body.model_dump()
    fields["applied_on"] = _iso(body.applied_on, "Date applied")
    app_id = store.add_application(fields)
    return enrich(store.get_application(app_id), settings_of(store), today())


def _app_or_404(store: Store, app_id: int) -> Dict[str, Any]:
    found = store.get_application(app_id)
    if not found:
        raise HTTPException(404, "application not found")
    return found


@app.get("/api/applications/{app_id}")
def get_application(app_id: int, store: Store = Depends(get_store)) -> Dict[str, Any]:
    return enrich(_app_or_404(store, app_id), settings_of(store), today())


@app.patch("/api/applications/{app_id}")
def patch_application(app_id: int, body: ApplicationPatch, store: Store = Depends(get_store)) -> Dict[str, Any]:
    _app_or_404(store, app_id)
    fields = body.model_dump(exclude_unset=True)
    if "applied_on" in fields:
        fields["applied_on"] = _iso(fields["applied_on"], "Date applied")
    if "due_at" in fields:
        fields["due_at"] = _due(fields["due_at"])
    store.update_application(app_id, fields)
    return enrich(store.get_application(app_id), settings_of(store), today())


@app.post("/api/applications/{app_id}/status")
def set_status(app_id: int, body: StatusIn, store: Store = Depends(get_store)) -> Dict[str, Any]:
    _app_or_404(store, app_id)
    if body.status not in STATUSES:
        raise HTTPException(400, "unknown status")
    store.set_status(app_id, body.status, _iso(body.on_date, "Date"), note=body.note.strip())
    return enrich(store.get_application(app_id), settings_of(store), today())


@app.post("/api/applications/{app_id}/restore")
def restore(app_id: int, body: RestoreIn, store: Store = Depends(get_store)) -> Dict[str, Any]:
    """Undo a status change."""
    _app_or_404(store, app_id)
    if body.status not in STATUSES:
        raise HTTPException(400, "unknown status")
    store.restore_application(
        app_id, status=body.status, applied_on=_iso(body.applied_on, "Date applied"), due_at=_due(body.due_at),
        snoozed_until=body.snoozed_until, event_ids=body.event_ids)
    return enrich(store.get_application(app_id), settings_of(store), today())


@app.post("/api/applications/{app_id}/snooze")
def snooze(app_id: int, days: int = Query(14, ge=1, le=90), store: Store = Depends(get_store)) -> Dict[str, Any]:
    _app_or_404(store, app_id)
    store.update_application(app_id, {"snoozed_until": (today() + timedelta(days=days)).isoformat()})
    return enrich(store.get_application(app_id), settings_of(store), today())


@app.post("/api/applications/{app_id}/followed-up")
def followed_up(app_id: int, store: Store = Depends(get_store)) -> Dict[str, Any]:
    """You nudged them today: hide it while they get a fair chance to answer."""
    _app_or_404(store, app_id)
    day = today()
    store.update_application(app_id, {
        "followed_up_on": day.isoformat(),
        "snoozed_until": (day + timedelta(days=insights.FOLLOW_UP_WAIT)).isoformat(),
    })
    return enrich(store.get_application(app_id), settings_of(store), day)


@app.delete("/api/applications/{app_id}/events/{event_id}")
def delete_event(app_id: int, event_id: int, store: Store = Depends(get_store)) -> Dict[str, Any]:
    _app_or_404(store, app_id)
    store.delete_event(app_id, event_id)
    return enrich(store.get_application(app_id), settings_of(store), today())


@app.delete("/api/applications/{app_id}")
def delete_application(app_id: int, store: Store = Depends(get_store)) -> Dict[str, bool]:
    _app_or_404(store, app_id)
    store.delete_application(app_id)
    return {"ok": True}


class ImportIn(BaseModel):
    text: str = Field(..., max_length=5_000_000)
    mapping: Optional[Dict[str, Optional[int]]] = None


@app.post("/api/import/preview")
def import_preview(body: ImportIn) -> Dict[str, Any]:
    try:
        return importer.preview(body.text, body.mapping)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/import/commit")
def import_commit(body: ImportIn, store: Store = Depends(get_store)) -> Dict[str, Any]:
    if not body.mapping or body.mapping.get("company") is None or body.mapping.get("role") is None:
        raise HTTPException(400, "choose the company and role columns first")
    try:
        return importer.commit(store, body.text, body.mapping, today())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


# ------------------------------------------------------------------ Simplify exports, imported by themselves

def _simplify_status(store: Store) -> Dict[str, Any]:
    s = settings_of(store)
    return {"enabled": s["simplify_auto"], "folder": s["simplify_folder"],
            "last": store.get_json("simplify:last"), "imported": False, "found": None, "error": None}


@app.get("/api/simplify")
def simplify_status(store: Store = Depends(get_store)) -> Dict[str, Any]:
    status = _simplify_status(store)
    try:
        newest = importer.newest_export(Path(status["folder"]))
        status["found"] = newest.name if newest else None
    except OSError as exc:
        status["error"] = _folder_problem(status["folder"], exc)
    return status


def _folder_problem(folder: str, exc: OSError) -> str:
    if isinstance(exc, PermissionError):
        return (f"this app isn't allowed to read {folder}. On a Mac, allow it in System Settings → "
                "Privacy & Security → Files and Folders")
    if isinstance(exc, FileNotFoundError):
        return f"there's no folder at {folder}"
    return f"couldn't read {folder} ({exc})"


@app.post("/api/simplify/sync")
def simplify_sync(force: bool = False, store: Store = Depends(get_store)) -> Dict[str, Any]:
    """Import the newest Simplify export in the watched folder, if it hasn't
    been imported yet. The website calls this when it opens and every minute
    while it's open; ``force`` imports even an export that was imported
    before (or with automatic importing off)."""
    status = _simplify_status(store)
    if not status["enabled"] and not force:
        return status
    try:
        newest = importer.newest_export(Path(status["folder"]))
        if not newest:
            return status
        status["found"] = newest.name
        mark = importer.fingerprint(newest)
        if not force and (status["last"] or {}).get("fingerprint") == mark:
            return status
        text = newest.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        status["error"] = _folder_problem(status["folder"], exc)
        return status
    try:
        rows = importer.read_csv(text)
        mapping = importer.guess_mapping(rows[0])
        if mapping.get("company") is None or mapping.get("role") is None:
            raise ValueError("it has no company or role column")
        result = importer.commit(store, text, mapping, today())
    except ValueError as exc:
        status["error"] = f"couldn't import {newest.name}: {exc}"
        return status
    status["last"] = {
        "fingerprint": mark, "file": newest.name,
        "saved_at": datetime.fromtimestamp(newest.stat().st_mtime).isoformat(timespec="minutes"),
        "imported_at": datetime.now().isoformat(timespec="minutes"),
        "result": result,
    }
    store.set_json("simplify:last", status["last"])
    status["imported"] = True
    return status


# ------------------------------------------------------------------ reminders: what's due, shown when you open the app

REMIND = ("follow_up", "let_go", "reapply")


def _reminders(store: Store) -> List[Dict[str, Any]]:
    report = ghosts(store)
    out = []
    for row in report["ghosted"] + report["stalled"]:
        advice = row.get("advice") or {}
        if advice.get("action") in REMIND:
            out.append({"key": f"{row['id']}:{advice['action']}", "id": row["id"], "company": row["company"],
                        "role": row["role"], "action": advice["action"], "label": advice["label"],
                        "why": (advice.get("why") or [""])[0], "links": row["links"]})
    return out


@app.get("/api/reminders")
def reminders(store: Store = Depends(get_store)) -> Dict[str, Any]:
    """What to do that you haven't been told about yet. The key changes when
    the advice does, so "follow up" and later "let it go" are separate."""
    seen = set(store.get_json("reminders:seen") or [])
    items = _reminders(store)
    order = {action: i for i, action in enumerate(REMIND)}
    fresh = sorted((i for i in items if i["key"] not in seen), key=lambda i: order[i["action"]])
    return {"items": fresh, "total": len(items)}


class SeenIn(BaseModel):
    keys: List[str] = Field(..., max_length=500)


@app.post("/api/reminders/seen")
def reminders_seen(body: SeenIn, store: Store = Depends(get_store)) -> Dict[str, int]:
    current = {i["key"] for i in _reminders(store)}
    seen = (set(store.get_json("reminders:seen") or []) | set(body.keys)) & current   # forget ones no longer due
    store.set_json("reminders:seen", sorted(seen))
    return {"seen": len(seen)}


# ------------------------------------------------------------------ showcase + ghosts

@app.get("/api/overview")
def overview(store: Store = Depends(get_store)) -> Dict[str, Any]:
    s = settings_of(store)
    data = insights.overview(store.list_applications(), today(), s["ghost_days"], s["stall_days"])
    profile = store.get_profile()
    data["profile"] = {k: profile.get(k) for k in ("name", "school", "major", "grad_month", "highlights")}
    data["brag"] = _cached_brag(store, data, profile)
    return data


def _brag_key(facts: str) -> str:
    return hashlib.sha256(facts.encode()).hexdigest()[:16]


def _cached_brag(store: Store, data: Dict[str, Any], profile: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    cached = store.get_json("brag")
    if not cached:
        return None
    cached["stale"] = cached.get("key") != _brag_key(insights.brag_facts(data, profile))
    return cached


@app.post("/api/brag")
def write_brag(store: Store = Depends(get_store)) -> Dict[str, Any]:
    s = settings_of(store)
    data = insights.overview(store.list_applications(), today(), s["ghost_days"], s["stall_days"])
    if not data["counts"]["applied"]:
        raise HTTPException(400, "add some applications first")
    profile = store.get_profile()
    facts = insights.brag_facts(data, profile)
    try:
        conn = connection(store)
        answer = conn.client.structured(conn.model, ai.BRAG_PROMPT, f"Write my summary.\n\n{facts}", ai.BRAG_SCHEMA,
                                        temperature=0.5)
    except ai.AIError as exc:
        raise HTTPException(503, f"AI: {exc}")
    summary = ai.first_sentences(str(answer.get("summary") or ""), 4)
    result = {
        "headline": str(answer.get("headline") or "").strip(),
        "summary": summary if not ai.unverified_numbers(summary, facts) else "",
        "wins": ai.checked(ai.items(answer.get("wins"), 4), facts),
        "model": conn.model,
        "key": _brag_key(facts),
        "written_on": today().isoformat(),
    }
    store.set_json("brag", result)
    return {**result, "stale": False}


@app.get("/api/ghosts")
def ghosts(store: Store = Depends(get_store)) -> Dict[str, Any]:
    s = settings_of(store)
    me = str(store.get_profile().get("name") or "").strip()
    return insights.ghost_report(store.list_applications(), today(), s["ghost_days"], s["stall_days"], me=me,
                                 contacts=store.list_contacts())


class BulkGhostIn(BaseModel):
    ids: List[int] = Field(..., max_length=1000)


@app.post("/api/ghosts/confirm")
def confirm_ghosts(body: BulkGhostIn, store: Store = Depends(get_store)) -> Dict[str, int]:
    """Mark several applications as ghosted at once."""
    done = 0
    for app_id in body.ids:
        found = store.get_application(app_id)
        if found and found["status"] in ("applied", "oa", "screen", "interview", "final"):
            store.set_status(app_id, "ghosted", today().isoformat())
            done += 1
    return {"marked": done}


# ------------------------------------------------------------------ people you know

class ContactIn(BaseModel):
    company: str = Field(..., min_length=1, max_length=200)
    name: str = Field("", max_length=200)
    kind: str = "other"
    on_date: Optional[str] = None
    note: str = Field("", max_length=2000)


def _contact_out(contact: Dict[str, Any]) -> Dict[str, Any]:
    return {**contact, "kind_label": CONTACT_KINDS.get(contact["kind"], "Other")}


@app.get("/api/contacts")
def list_contacts(company: Optional[str] = None, store: Store = Depends(get_store)) -> List[Dict[str, Any]]:
    """Everyone you've recorded, or just the people at one company (matched
    loosely, so 'Zillow Group' and 'zillow' differ but 'Zillow, Inc.' doesn't)."""
    found = store.list_contacts()
    if company is not None:
        key = insights.company_key(company)
        found = [c for c in found if insights.company_key(c["company"]) == key]
    return [_contact_out(c) for c in found]


@app.post("/api/contacts")
def add_contact(body: ContactIn, store: Store = Depends(get_store)) -> Dict[str, Any]:
    if body.kind not in CONTACT_KINDS:
        raise HTTPException(400, "unknown kind of contact")
    fields = body.model_dump()
    fields["on_date"] = _iso(body.on_date, "Date")
    return _contact_out(store.get_contact(store.add_contact(fields)))


@app.delete("/api/contacts/{contact_id}")
def delete_contact(contact_id: int, store: Store = Depends(get_store)) -> Dict[str, bool]:
    if not store.get_contact(contact_id):
        raise HTTPException(404, "contact not found")
    store.delete_contact(contact_id)
    return {"ok": True}


# ------------------------------------------------------------------ Ask AI

class ChatIn(BaseModel):
    content: str = Field(..., min_length=1, max_length=8000)


def _chat_or_404(store: Store, chat_id: int) -> Dict[str, Any]:
    found = store.get_chat(chat_id)
    if not found:
        raise HTTPException(404, "chat not found")
    return found


@app.get("/api/chats")
def list_chats(store: Store = Depends(get_store)) -> List[Dict[str, Any]]:
    return store.list_chats()


@app.post("/api/chats")
def new_chat(store: Store = Depends(get_store)) -> Dict[str, Any]:
    return store.get_chat(store.add_chat())


@app.get("/api/chats/{chat_id}")
def get_chat(chat_id: int, store: Store = Depends(get_store)) -> Dict[str, Any]:
    return _chat_or_404(store, chat_id)


@app.delete("/api/chats/{chat_id}")
def delete_chat(chat_id: int, store: Store = Depends(get_store)) -> Dict[str, bool]:
    _chat_or_404(store, chat_id)
    store.delete_chat(chat_id)
    return {"ok": True}


@app.post("/api/chats/{chat_id}/messages")
def send_message(chat_id: int, body: ChatIn, store: Store = Depends(get_store)) -> StreamingResponse:
    """Ask the AI. The answer streams back as lines of JSON: {"delta": text}
    while it writes, then {"done": true, "message": ...} once it's saved, or
    {"error": reason}. The question and answer are saved together, only once
    the answer is complete."""
    found = _chat_or_404(store, chat_id)
    question = body.content.strip()
    if not question:
        raise HTTPException(400, "Type a question first")
    try:
        conn = connection(store)
    except ai.AIError as exc:
        raise HTTPException(503, f"The AI is off: {exc}.")
    day = today()
    fact_text = chat.facts(store, day, settings_of(store))
    messages = chat.build_messages(fact_text, found["messages"], question, day)
    known = "\n".join([fact_text, question, *(m["content"] for m in found["messages"] if m["role"] == "user")])
    path = database_path()

    def stream() -> Iterator[str]:
        parts: List[str] = []
        try:
            for piece in conn.client.chat_stream(conn.model, messages):
                parts.append(piece)
                yield json.dumps({"delta": piece}) + "\n"
        except ai.AIError as exc:
            yield json.dumps({"error": f"The AI stopped: {exc}"}) + "\n"
            return
        answer = "".join(parts).strip()
        if not answer:
            yield json.dumps({"error": "The AI sent back an empty answer. Try again."}) + "\n"
            return
        own = Store(path)   # this runs after the request's own connection has closed
        try:
            if not own.get_chat(chat_id):
                yield json.dumps({"error": "That chat was deleted."}) + "\n"
                return
            own.add_exchange(chat_id, question, answer, conn.model, chat.unverified(answer, known))
            saved = own.get_chat(chat_id)
        finally:
            own.close()
        yield json.dumps({"done": True, "title": saved["title"], "message": saved["messages"][-1]}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


# ------------------------------------------------------------------ resume + profile

@app.get("/api/resume")
def get_resume(store: Store = Depends(get_store)) -> Dict[str, Any]:
    stored = store.get_resume()
    return {"resume": {k: stored[k] for k in ("filename", "parsed_by", "uploaded_at")} | {"chars": len(stored["text"])}
            if stored else None, "profile": store.get_profile()}


@app.get("/api/resume/text")
def get_resume_text(store: Store = Depends(get_store)) -> Dict[str, str]:
    stored = store.get_resume()
    if not stored:
        raise HTTPException(404, "no resume uploaded")
    return {"text": stored["text"]}


@app.post("/api/resume")
async def upload_resume(request: Request, filename: str = Query(..., max_length=200), use_ai: bool = True,
                        store: Store = Depends(get_store)) -> Dict[str, Any]:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk[:resume.MAX_BYTES + 1 - len(data)]   # the rest is dropped, so a huge file can't fill memory
    try:
        text = resume.extract_text(filename, bytes(data))
    except resume.ResumeError as exc:
        raise HTTPException(400, str(exc))
    parsed = resume.read_rules(text)
    parsed_by, ai_note = "rules", None
    if use_ai:
        conn = try_connection(store)
        if conn:
            try:
                answer = conn.client.structured(conn.model, ai.RESUME_PROMPT, f"Resume:\n\n{text[:12000]}",
                                                ai.RESUME_SCHEMA)
                parsed = resume.merge(parsed, answer, text)
                parsed_by = conn.model
            except ai.AIError as exc:
                ai_note = f"The AI couldn't read it ({exc}), so it was read with built-in rules."
        else:
            ai_note = "The AI is off, so the resume was read with built-in rules. Check the fields below."
    store.save_resume(filename, text, parsed, parsed_by)
    profile = resume.profile_from(parsed, store.get_profile())
    store.save_profile(profile)
    return {**get_resume(store), "note": ai_note}


@app.delete("/api/resume")
def delete_resume(store: Store = Depends(get_store)) -> Dict[str, bool]:
    store.delete_resume()
    return {"ok": True}


class ProfileIn(BaseModel):
    name: Optional[str] = None
    school: Optional[str] = None
    degree: Optional[str] = Field(None, pattern="^(associate|bachelor|master|phd)?$")
    major: Optional[str] = None
    grad_month: Optional[str] = Field(None, pattern=r"^(\d{4}-\d{2})?$")
    gpa: Optional[float] = Field(None, ge=0, le=4.0)
    needs_sponsorship: Optional[bool] = None
    skills: List[str] = Field(default_factory=list, max_length=200)
    internships: int = Field(0, ge=0, le=20)
    other_roles: int = Field(0, ge=0, le=20)
    projects: int = Field(0, ge=0, le=50)
    highlights: List[str] = Field(default_factory=list, max_length=12)
    target_roles: List[str] = Field(default_factory=list, max_length=20)


@app.put("/api/profile")
def put_profile(body: ProfileIn, store: Store = Depends(get_store)) -> Dict[str, Any]:
    """Change the fields sent; anything left out (including what the resume
    listed, like experiences) stays as it was."""
    profile = store.get_profile()
    values = body.model_dump(exclude_unset=True)
    if "skills" in values:
        values["skills"] = list(dict.fromkeys(s.strip() for s in values["skills"] if s.strip()))
    for key in ("degree", "grad_month"):
        if key in values:
            values[key] = values[key] or None
    profile.update(values)
    store.save_profile(profile)
    return profile


# ------------------------------------------------------------------ odds checks

class OddsIn(BaseModel):
    job_text: str = Field(..., min_length=80, max_length=40000)
    company: str = Field("", max_length=200)
    role: str = Field("", max_length=200)
    application_id: Optional[int] = None
    selectivity: Optional[str] = Field(None, pattern="^(typical|selective|elite)$")
    use_ai: bool = True


def _score(store: Store, record: Dict[str, Any], selectivity: str) -> Dict[str, Any]:
    stored = store.get_resume()
    return odds.score(store.get_profile(), record["requirements"], stored["text"] if stored else "", selectivity,
                      odds.track_record(store.list_applications(), record["company"], record["role"]))


class PostingIn(BaseModel):
    url: str = Field(..., min_length=8, max_length=2000)


@app.post("/api/odds/fetch")
def fetch_posting(body: PostingIn) -> Dict[str, Any]:
    """The posting's text from its link, to fill in the odds check."""
    try:
        return postings.fetch(body.url)
    except postings.PostingError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/odds")
def check_odds(body: OddsIn, store: Store = Depends(get_store)) -> Dict[str, Any]:
    if not store.get_profile().get("skills") and not store.get_resume():
        raise HTTPException(400, "upload your resume first (Resume page) so there's something to compare")
    company, role = body.company.strip(), body.role.strip()
    if body.application_id:
        linked = _app_or_404(store, body.application_id)
        company, role = company or linked["company"], role or linked["role"]

    requirements = odds.read_rules(body.job_text)
    model, note = "rules", None
    if body.use_ai:
        conn = try_connection(store)
        if conn:
            try:
                answer = conn.client.structured(conn.model, ai.JOB_PROMPT,
                                                f"Job posting:\n\n<<<\n{body.job_text[:16000]}\n>>>", ai.JOB_SCHEMA)
                requirements = odds.merge_ai(requirements, answer, body.job_text)
                model = conn.model
            except ai.AIError as exc:
                note = f"The AI couldn't read the posting ({exc}); built-in rules were used."
        else:
            note = "The AI is off, so the posting was read with built-in rules."
    company = company or requirements.get("company") or ""
    role = role or requirements.get("role") or ""
    selectivity = body.selectivity or odds.guess_selectivity(company)
    record = {"application_id": body.application_id, "company": company or "Unknown company",
              "role": role or "Internship", "job_text": body.job_text, "requirements": requirements,
              "model": model, "summary": None}
    record["result"] = _score(store, record, selectivity)
    analysis_id = store.add_analysis(record)
    return {**store.get_analysis(analysis_id), "note": note}


@app.get("/api/odds")
def list_odds(store: Store = Depends(get_store)) -> List[Dict[str, Any]]:
    return [{k: a[k] for k in ("id", "company", "role", "created_at", "application_id")}
            | {"score": a["result"]["score"], "band": a["result"]["band"], "band_label": a["result"]["band_label"]}
            for a in store.list_analyses()]


def _analysis_or_404(store: Store, analysis_id: int) -> Dict[str, Any]:
    found = store.get_analysis(analysis_id)
    if not found:
        raise HTTPException(404, "odds check not found")
    return found


@app.get("/api/odds/{analysis_id}")
def get_odds(analysis_id: int, store: Store = Depends(get_store)) -> Dict[str, Any]:
    return _analysis_or_404(store, analysis_id)


class RescoreIn(BaseModel):
    selectivity: Optional[str] = Field(None, pattern="^(typical|selective|elite)$")
    required_skills: Optional[List[str]] = Field(None, max_length=60)
    preferred_skills: Optional[List[str]] = Field(None, max_length=60)


@app.post("/api/odds/{analysis_id}/rescore")
def rescore(analysis_id: int, body: RescoreIn, store: Store = Depends(get_store)) -> Dict[str, Any]:
    """Score again, e.g. after editing your profile, changing the company's
    selectivity, or correcting the skills read from the posting."""
    record = _analysis_or_404(store, analysis_id)
    for key in ("required_skills", "preferred_skills"):
        value = getattr(body, key)
        if value is not None:
            record["requirements"][key] = list(dict.fromkeys(v.strip() for v in value if v.strip()))
    result = _score(store, record, body.selectivity or record["result"]["selectivity"])
    with store.db:
        store.db.execute("UPDATE analyses SET result = ?, requirements = ?, summary = NULL WHERE id = ?",
                         (json.dumps(result), json.dumps(record["requirements"]), analysis_id))
    return store.get_analysis(analysis_id)


@app.post("/api/odds/{analysis_id}/summary")
def odds_summary(analysis_id: int, use_ai: bool = True, store: Store = Depends(get_store)) -> Dict[str, Any]:
    record = _analysis_or_404(store, analysis_id)
    result = record["result"]
    fallback = odds.template_summary(result)
    if use_ai:
        facts = odds.facts(result, record["company"], record["role"])
        try:
            conn = connection(store)
            answer = conn.client.structured(conn.model, ai.VERDICT_PROMPT, f"Explain my odds.\n\n{facts}",
                                            ai.VERDICT_SCHEMA, temperature=0.3)
        except ai.AIError as exc:
            summary = {**fallback, "by": "rules", "note": f"AI: {exc}"}
        else:
            headline = str(answer.get("headline") or "").strip()
            summary = {
                "headline": headline if headline and not ai.unverified_numbers(headline, facts) else fallback["headline"],
                "strengths": ai.checked(ai.items(answer.get("strengths"), 3), facts) or fallback["strengths"],
                "gaps": ai.checked(ai.items(answer.get("gaps"), 3), facts) or fallback["gaps"],
                "next_steps": ai.checked(ai.items(answer.get("next_steps"), 3), facts) or fallback["next_steps"],
                "by": conn.model,
            }
    else:
        summary = {**fallback, "by": "rules"}
    store.set_analysis_summary(analysis_id, summary, summary["by"])
    return store.get_analysis(analysis_id)


@app.delete("/api/odds/{analysis_id}")
def delete_odds(analysis_id: int, store: Store = Depends(get_store)) -> Dict[str, bool]:
    _analysis_or_404(store, analysis_id)
    store.delete_analysis(analysis_id)
    return {"ok": True}


@app.get("/api/meta")
def meta() -> Dict[str, Any]:
    return {"statuses": [{"key": s, "label": LABELS[s]} for s in STATUSES],
            "contact_kinds": [{"key": k, "label": v} for k, v in CONTACT_KINDS.items()],
            "selectivity": [{"key": k, "label": v} for k, v in odds.SELECTIVITY.items()]}


# ------------------------------------------------------------------ the website

mimetypes.add_type("application/manifest+json", ".webmanifest")   # not known on every computer
# Check for a newer page each time: an app window has no reload button.
FRESH = {"Cache-Control": "no-cache"}

if FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def site(path: str) -> FileResponse:
        try:
            target = (FRONTEND_DIST / path).resolve()
        except ValueError:                  # characters no file name can have
            raise HTTPException(404, "not found")
        if path and target.is_file() and FRONTEND_DIST.resolve() in target.parents:
            return FileResponse(target, headers=FRESH)
        return FileResponse(FRONTEND_DIST / "index.html", headers=FRESH)
