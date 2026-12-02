import { useState, type FormEvent } from "react";
import { api, CONTACT_KINDS, type Contact, type ContactKind } from "../api";
import { shortDate, todayISO } from "../format";
import { useAsync } from "../hooks";
import { ErrorText, Sheet, toast } from "./ui";

/** Add someone you've talked to at a company: a coffee chat, a recruiter, a referral. */
export function ContactForm({ company, onSaved, onCancel }: {
  company: string; onSaved: (c: Contact) => void; onCancel?: () => void;
}) {
  const [form, setForm] = useState({ name: "", kind: "coffee_chat" as ContactKind, on_date: "", note: "" });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const saved = await api.addContact({ company, ...form, on_date: form.on_date || null });
      toast(`Added to the people you know at ${company}`);
      onSaved(saved);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  };
  return (
    <form className="stack" onSubmit={submit} style={{ gap: 10 }}>
      <div className="form-grid">
        <label className="lbl">
          How you know them
          <select className="field" value={form.kind} onChange={set("kind")}>
            {Object.entries(CONTACT_KINDS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="lbl"><span>Their name <span className="muted">(optional)</span></span>
          <input className="field" value={form.name} onChange={set("name")} placeholder="Sam Lee" />
        </label>
        <label className="lbl"><span>When <span className="muted">(optional)</span></span>
          <input className="field" type="date" value={form.on_date} max={todayISO()} onChange={set("on_date")} />
        </label>
      </div>
      <label className="lbl"><span>Note <span className="muted">(optional)</span></span>
        <textarea className="field" style={{ minHeight: 60 }} value={form.note} onChange={set("note")}
          placeholder="How it went, what you talked about, whether they offered to refer you" />
      </label>
      <ErrorText error={error} />
      <div className="row">
        <button className="btn primary" disabled={saving}>Save</button>
        {onCancel && <button type="button" className="btn ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

/** The people you know at one company, with a way to add or remove them. */
export function PeopleAt({ company, onChanged }: { company: string; onChanged: () => void }) {
  const [version, setVersion] = useState(0);
  const people = useAsync(() => api.contacts(company), [company, version]);
  const [adding, setAdding] = useState(false);
  const changed = () => {
    setVersion((v) => v + 1);
    onChanged();
  };

  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="spread">
        <h3>People you know at {company}</h3>
        {!adding && <button className="btn small" onClick={() => setAdding(true)}>Add someone</button>}
      </div>
      {people.error && <ErrorText error={people.error} />}
      {people.data && people.data.length === 0 && !adding && (
        <p className="hint">
          No one yet. Coffee chats, recruiters and referrals count: the Ghosted page uses them to tell you who to ask.
        </p>
      )}
      {people.data && people.data.length > 0 && (
        <ul className="people">
          {people.data.map((c) => (
            <li key={c.id}>
              <div>
                <strong>{c.name || "Someone"}</strong>
                <span className="muted"> · {c.kind_label}{c.on_date ? ` · ${shortDate(c.on_date)}` : ""}</span>
                {c.note && <div className="small" style={{ color: "var(--text-2)" }}>{c.note}</div>}
              </div>
              <button className="btn ghost small" aria-label={`Remove ${c.name || "this contact"}`} onClick={async () => {
                await api.deleteContact(c.id);
                toast("Removed");
                changed();
              }}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      {adding && (
        <ContactForm company={company} onCancel={() => setAdding(false)} onSaved={() => {
          setAdding(false);
          changed();
        }} />
      )}
    </div>
  );
}

/** From a Ghosted card: "I know someone there". */
export function KnowSomeoneSheet({ company, onClose, onSaved }: { company: string; onClose: () => void; onSaved: () => void }) {
  return (
    <Sheet title={`Someone you know at ${company}`}
      subtitle="Anyone you've talked to there counts. The advice will suggest asking them about your application."
      onClose={onClose}>
      <ContactForm company={company} onCancel={onClose} onSaved={() => {
        onSaved();
        onClose();
      }} />
    </Sheet>
  );
}
