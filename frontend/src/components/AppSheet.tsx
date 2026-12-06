import { useState, type FormEvent } from "react";
import { api, STATUSES, STATUS_LABELS, type Application, type Status } from "../api";
import { ago, shortDate, todayISO } from "../format";
import { go, useAsync } from "../hooks";
import { ErrorText, JobLinks, Sheet, Spinner, StatusChip, toast } from "./ui";
import { PeopleAt } from "./People";

/** One application: its details, a status update, and its history. */
export function AppSheet({ id, onClose, onChange }: { id: number; onClose: () => void; onChange: () => void }) {
  const loaded = useAsync(() => api.application(id), [id]);
  const [app, setApp] = useState<Application | null>(null);
  const current = app ?? loaded.data ?? null;

  const changed = (next: Application) => {
    setApp(next);
    onChange();
  };

  if (!current) {
    return (
      <Sheet title="Application" onClose={onClose}>
        {loaded.error ? <ErrorText error={loaded.error} /> : <Spinner label="Loading" />}
      </Sheet>
    );
  }
  return (
    <Sheet title={current.company} subtitle={current.role} onClose={onClose}>
      <div className="row">
        <StatusChip status={current.status} />
        {current.furthest !== current.status && !["saved", "applied"].includes(current.furthest) && (
          <span className="badge neutral">Reached {current.furthest_label.toLowerCase()}</span>
        )}
        {current.ghost && <GhostBadge app={current} />}
        {current.followed_up_on && current.followed_up_on >= (current.last_activity ?? "") && (
          <span className="badge neutral">Followed up {shortDate(current.followed_up_on)}</span>
        )}
      </div>
      {(current.links.simplify || current.links.posting) && (
        <div className="row"><JobLinks links={current.links} className="btn small" /></div>
      )}
      <StatusForm app={current} onSaved={changed} />
      <div className="divider" />
      <Timeline app={current} onChanged={changed} />
      <div className="divider" />
      <PeopleAt company={current.company} onChanged={onChange} />
      <div className="divider" />
      <DetailsForm app={current} onSaved={changed} />
      <div className="divider" />
      <div className="row">
        <button className="btn" onClick={() => go("odds", { app: current.id })}>Check my odds for this</button>
        {current.ghost && (
          <button className="btn ghost" onClick={async () => changed(await api.snooze(current.id, 14))}>
            Still hopeful (wait 2 more weeks)
          </button>
        )}
        <span style={{ flex: 1 }} />
        <button
          className="btn danger"
          onClick={async () => {
            if (!window.confirm(`Delete ${current.company} – ${current.role} and its history? This can't be undone.`)) return;
            await api.deleteApplication(current.id);
            toast("Application deleted");
            onChange();
            onClose();
          }}
        >
          Delete
        </button>
      </div>
    </Sheet>
  );
}

export function GhostBadge({ app }: { app: Pick<Application, "ghost"> }) {
  if (!app.ghost) return null;
  const { kind, days_silent } = app.ghost;
  const text = kind === "ghosted" ? "Ghosted" : kind === "stalled" ? "Stalled" : "Going quiet";
  return (
    <span className={`badge ${kind === "quiet" ? "neutral" : "warn"}`} title={`No news for ${days_silent} days`}>
      {kind === "quiet" ? "◔" : "⚠"} {text} · {days_silent}d
    </span>
  );
}

function StatusForm({ app, onSaved }: { app: Application; onSaved: (a: Application) => void }) {
  const [status, setStatus] = useState<Status>(app.status);
  const [date, setDate] = useState(todayISO());
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.setStatus(app.id, status, date, note));
      setNote("");
      toast(`Status: ${STATUS_LABELS[status]}`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="stack" onSubmit={submit} style={{ gap: 10 }}>
      <h3>Update status</h3>
      <div className="form-grid">
        <label className="lbl">
          New status
          <select className="field" value={status} onChange={(e) => setStatus(e.target.value as Status)}>
            {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}
          </select>
        </label>
        <label className="lbl">
          When
          <input className="field" type="date" value={date} max={todayISO()} onChange={(e) => setDate(e.target.value)} />
        </label>
      </div>
      <label className="lbl">
        Note (optional)
        <input className="field" value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. HackerRank, 90 minutes" />
      </label>
      <ErrorText error={error} />
      <div><button className="btn primary" disabled={busy || (status === app.status && !note)}>Save status</button></div>
    </form>
  );
}

function Timeline({ app, onChanged }: { app: Application; onChanged: (a: Application) => void }) {
  if (!app.events.length) return <p className="hint">Not applied yet.</p>;
  return (
    <div className="stack" style={{ gap: 6 }}>
      <h3>History</h3>
      <div className="timeline">
        {app.events.map((ev) => (
          <div className="ev" key={ev.id}>
            <span className="line" />
            <div>
              <div style={{ fontWeight: 600, fontSize: 14 }}>{STATUS_LABELS[ev.status]}</div>
              <div className="hint">
                {shortDate(ev.on_date)} · {ago(ev.on_date)}
                {ev.estimated && " · date estimated at import"}
                {ev.note && ` · ${ev.note}`}
              </div>
            </div>
            {ev.status !== "applied" && (
              <button
                className="btn ghost small"
                title="Remove this step"
                onClick={async () => onChanged(await api.deleteEvent(app.id, ev.id))}
              >
                ✕
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function DetailsForm({ app, onSaved }: { app: Application; onSaved: (a: Application) => void }) {
  const [form, setForm] = useState({
    company: app.company, role: app.role, applied_on: app.applied_on ?? "", location: app.location, url: app.url,
    notes: app.notes,
  });
  const [error, setError] = useState<string | null>(null);
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  const dirty = JSON.stringify(form) !== JSON.stringify({
    company: app.company, role: app.role, applied_on: app.applied_on ?? "", location: app.location, url: app.url,
    notes: app.notes,
  });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      onSaved(await api.updateApplication(app.id, { ...form, applied_on: form.applied_on || null }));
      toast("Saved");
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return (
    <form className="stack" onSubmit={submit} style={{ gap: 10 }}>
      <h3>Details</h3>
      <div className="form-grid">
        <label className="lbl">Company<input className="field" value={form.company} onChange={set("company")} required /></label>
        <label className="lbl">Role<input className="field" value={form.role} onChange={set("role")} required /></label>
        <label className="lbl">Date applied<input className="field" type="date" value={form.applied_on} max={todayISO()} onChange={set("applied_on")} /></label>
        <label className="lbl">Location<input className="field" value={form.location} onChange={set("location")} /></label>
      </div>
      <label className="lbl">
        Posting link
        <input className="field" type="url" value={form.url} onChange={set("url")} placeholder="https://" />
      </label>
      <label className="lbl">Notes<textarea className="field" style={{ minHeight: 70 }} value={form.notes} onChange={set("notes")} /></label>
      <ErrorText error={error} />
      <div><button className="btn" disabled={!dirty}>Save details</button></div>
    </form>
  );
}

/** Adding an application by hand. */
export function AddSheet({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const [form, setForm] = useState({ company: "", role: "", status: "applied" as Status, applied_on: todayISO(), location: "", url: "" });
  const [error, setError] = useState<string | null>(null);
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.addApplication({ ...form, applied_on: form.status === "saved" ? null : form.applied_on });
      toast(`Added ${form.company}`);
      onAdded();
      onClose();
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return (
    <Sheet title="Add an application" onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <div className="form-grid">
          <label className="lbl">Company<input className="field" value={form.company} onChange={set("company")} required autoFocus /></label>
          <label className="lbl">Role<input className="field" value={form.role} onChange={set("role")} required placeholder="Software Engineering Intern" /></label>
          <label className="lbl">
            Status
            <select className="field" value={form.status} onChange={set("status")}>
              {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}
            </select>
          </label>
          {form.status !== "saved" && (
            <label className="lbl">Date applied<input className="field" type="date" value={form.applied_on} max={todayISO()} onChange={set("applied_on")} /></label>
          )}
          <label className="lbl">Location<input className="field" value={form.location} onChange={set("location")} /></label>
        </div>
        <label className="lbl">Posting link<input className="field" type="url" value={form.url} onChange={set("url")} placeholder="https://" /></label>
        <ErrorText error={error} />
        <div><button className="btn primary">Add application</button></div>
      </form>
    </Sheet>
  );
}
