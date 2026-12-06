import { useEffect, useRef, useState, type FormEvent } from "react";
import type { PageProps } from "../App";
import { api, type Analysis, type Posting, type Selectivity, type SkillCheck } from "../api";
import { ErrorText, MeterRow, Spinner, StatusChip, toast } from "../components/ui";
import { monthLabel, plural, shortDate } from "../format";
import { go, useAsync } from "../hooks";

const SELECTIVITY: { id: Selectivity | null; label: string }[] = [
  { id: null, label: "Auto" },
  { id: "typical", label: "Typical" },
  { id: "selective", label: "Selective" },
  { id: "elite", label: "Very selective" },
];
const BAND_ICON = { strong: "✓", competitive: "◆", reach: "!", long_shot: "✕" };

export function Odds({ ai, version, params }: PageProps & { params: URLSearchParams }) {
  const history = useAsync(api.odds, [version]);
  const resume = useAsync(api.resume, [version]);
  const [selected, setSelected] = useState<number | null>(Number(params.get("check")) || null);
  const [creating, setCreating] = useState(!params.get("check"));
  const listVersion = history.reload;

  useEffect(() => {
    const id = Number(params.get("check"));
    if (id) {
      setSelected(id);
      setCreating(false);
    } else if (params.get("app")) {
      setCreating(true);
    }
  }, [params]);

  const hasResume = !!resume.data?.resume || !!resume.data?.profile.skills?.length;
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Odds check</h1>
          <p>Paste a posting for an honest read: hard requirements first, then how well you fit, then what to do.</p>
        </div>
        {!creating && <button className="btn primary" onClick={() => { setCreating(true); go("odds"); }}>New check</button>}
      </div>

      {resume.data && !hasResume && (
        <div className="banner warn">
          Upload your resume first, so there's something to compare the posting with.{" "}
          <a href="#/resume">Go to Resume</a>
        </div>
      )}

      <div className="grid-3-1">
        <div className="stack">
          {creating ? (
            <NewCheck aiOn={!!ai?.on} model={ai?.model} appId={Number(params.get("app")) || null}
              onDone={(a) => { listVersion(); setCreating(false); go("odds", { check: a.id }); }} />
          ) : selected ? (
            <CheckView id={selected} aiOn={!!ai?.on} onDeleted={() => { listVersion(); setCreating(true); go("odds"); }}
              onChanged={listVersion} />
          ) : null}
        </div>
        <aside className="card" style={{ padding: 10 }}>
          <h2 style={{ padding: "8px 10px" }}>Past checks</h2>
          {!history.data?.length ? (
            <p className="hint" style={{ padding: "0 10px 10px" }}>Your checks will be listed here.</p>
          ) : (
            history.data.map((h) => (
              <div key={h.id} className="history-item" aria-current={!creating && selected === h.id}
                onClick={() => go("odds", { check: h.id })}>
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 650, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{h.company}</div>
                  <div className="hint" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{h.role}</div>
                </div>
                <BandBadge band={h.band} label={h.band_label} />
              </div>
            ))
          )}
        </aside>
      </div>
    </div>
  );
}

function BandBadge({ band, label }: { band: keyof typeof BAND_ICON; label: string }) {
  const tone = band === "strong" ? "good" : band === "competitive" ? "neutral" : band === "reach" ? "warn" : "bad";
  return <span className={`badge ${tone}`} style={{ flex: "none" }}>{BAND_ICON[band]} {label}</span>;
}

function NewCheck({ aiOn, model, appId, onDone }: {
  aiOn: boolean; model?: string; appId: number | null; onDone: (a: Analysis) => void;
}) {
  const apps = useAsync(api.applications, []);
  const [form, setForm] = useState({ job_text: "", company: "", role: "", application_id: appId, selectivity: null as Selectivity | null });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [link, setLink] = useState("");
  const [fetching, setFetching] = useState(false);
  const [fetched, setFetched] = useState<Posting | null>(null);
  const autoFetched = useRef<number | null>(null);

  useEffect(() => setForm((f) => ({ ...f, application_id: appId })), [appId]);

  const getPosting = async (url = link) => {
    if (!url.trim()) return;
    setFetching(true);
    setError(null);
    try {
      const posting = await api.fetchPosting(url.trim());
      setFetched(posting);
      setForm((f) => ({ ...f, job_text: posting.text, company: f.company || posting.company, role: f.role || posting.title }));
    } catch (err) {
      setFetched(null);
      setError((err as Error).message);
    } finally {
      setFetching(false);
    }
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const analysis = await api.checkOdds(form);
      if (analysis.note) toast(analysis.note);
      onDone(analysis);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const linked = apps.data?.find((a) => a.id === form.application_id);

  // Coming from an application with a saved link: fill in its posting right away.
  useEffect(() => {
    if (!linked?.url || autoFetched.current === linked.id) return;
    autoFetched.current = linked.id;
    setLink(linked.url);
    if (!form.job_text.trim()) getPosting(linked.url);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [linked?.id]);

  return (
    <form className="card stack" onSubmit={submit}>
      <div className="stack" style={{ gap: 6 }}>
        <label className="lbl" htmlFor="posting-link">Link to the posting</label>
        <div className="row" style={{ flexWrap: "nowrap" }}>
          <input id="posting-link" className="field" type="url" value={link} onChange={(e) => setLink(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); getPosting(); } }}
            placeholder="https://… from Simplify, Greenhouse, Lever, Ashby or a careers page" />
          <button type="button" className="btn" onClick={() => getPosting()} disabled={!link.trim() || fetching}>Get posting</button>
        </div>
        {fetching ? <Spinner label="Reading the posting" /> : fetched ? (
          <span className="hint">Read from {fetched.source}{fetched.title ? `: ${fetched.title}` : ""}. Check it below before you run the check.</span>
        ) : <span className="hint">Or paste the posting below. Workday and some careers sites only work by pasting.</span>}
      </div>
      <label className="lbl">
        The job posting
        <textarea className="field" style={{ minHeight: 240 }} required minLength={80} value={form.job_text}
          onChange={(e) => setForm({ ...form, job_text: e.target.value })}
          placeholder="Paste the whole posting: responsibilities, qualifications, the fine print about graduation dates and sponsorship." />
      </label>
      <div className="form-grid">
        <label className="lbl">
          For an application (optional)
          <select className="field" value={form.application_id ?? ""}
            onChange={(e) => setForm({ ...form, application_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">— none —</option>
            {apps.data?.map((a) => <option key={a.id} value={a.id}>{a.company} · {a.role}</option>)}
          </select>
        </label>
        {!linked && (
          <>
            <label className="lbl">Company<input className="field" value={form.company} placeholder="Read from the posting"
              onChange={(e) => setForm({ ...form, company: e.target.value })} /></label>
            <label className="lbl">Role<input className="field" value={form.role} placeholder="Read from the posting"
              onChange={(e) => setForm({ ...form, role: e.target.value })} /></label>
          </>
        )}
      </div>
      <div className="stack" style={{ gap: 6 }}>
        <span className="lbl">How selective is the company?</span>
        <div className="segmented" role="group">
          {SELECTIVITY.map((s) => (
            <button type="button" key={s.label} aria-pressed={form.selectivity === s.id}
              onClick={() => setForm({ ...form, selectivity: s.id })}>{s.label}</button>
          ))}
        </div>
        <span className="hint">Auto guesses from the company name (big tech, quant and top banks count as very selective).</span>
      </div>
      <ErrorText error={error} />
      <div className="row">
        <button className="btn primary" disabled={busy}>Check my odds</button>
        {busy && <Spinner label={aiOn ? `${model} is reading the posting (10–40 s)` : "Reading the posting"} />}
        {!aiOn && !busy && <span className="hint">AI is off, so built-in rules will read the posting.</span>}
      </div>
    </form>
  );
}

function CheckView({ id, aiOn, onDeleted, onChanged }: { id: number; aiOn: boolean; onDeleted: () => void; onChanged: () => void }) {
  const loaded = useAsync(() => api.oddsCheck(id), [id]);
  const [check, setCheck] = useState<Analysis | null>(null);
  const [writing, setWriting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const a = check && check.id === id ? check : loaded.data ?? null;

  const summarize = async () => {
    setWriting(true);
    setError(null);
    try {
      setCheck(await api.summarize(id));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setWriting(false);
    }
  };

  // Write the explanation as soon as a check without one is shown (once per
  // version of the check: rescoring clears it, and it's written again).
  const asked = useRef<string | null>(null);
  useEffect(() => {
    const key = a ? `${a.id}:${a.result.score}:${a.result.selectivity}:${a.result.band}` : null;
    if (a && !a.summary && asked.current !== key) {
      asked.current = key;
      summarize();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a?.id, a?.summary]);

  const rescore = async (body: Parameters<typeof api.rescore>[1]) => {
    setError(null);
    asked.current = null;
    try {
      setCheck(await api.rescore(id, body));
      onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  if (!a) return loaded.error ? <ErrorText error={loaded.error} /> : <Spinner label="Loading" />;
  const r = a.result;
  const req = a.requirements;
  return (
    <>
      <section className={`verdict b-${r.band}`}>
        <div className="spread">
          <div>
            <div className="muted small" style={{ fontWeight: 600 }}>{a.company} · {a.role}</div>
            <div className="band"><span className="icon" aria-hidden>{BAND_ICON[r.band]}</span>{r.band_label}</div>
          </div>
          <div style={{ textAlign: "right" }}>
            <div style={{ fontSize: 30, fontWeight: 750 }} className="tabular">{r.score}<span className="muted" style={{ fontSize: 16 }}>/100</span></div>
            <div className="hint" style={{ color: "var(--text-2)" }}>fit score</div>
          </div>
        </div>
        <div>
          <div className="score-track"><span style={{ width: `${r.score}%` }} /></div>
          <div className="score-ticks" aria-hidden>
            <span style={{ left: 0, transform: "none" }}>Long shot</span>
            <span style={{ left: "45%" }}>Reach</span>
            <span style={{ left: "60%" }}>Competitive</span>
            <span style={{ left: "75%" }}>Strong</span>
          </div>
        </div>
        {a.summary ? <p style={{ fontSize: 16, fontWeight: 600 }}>{a.summary.headline}</p>
          : <div className="skeleton" style={{ width: "70%" }} />}
        <ul className="points" style={{ color: "var(--text-2)" }}>{r.reasons.map((x) => <li key={x}>{x}</li>)}</ul>
      </section>

      <section className="card">
        <div className="card-head"><h2>Hard requirements</h2><span className="hint">Missing one usually means an automatic rejection</span></div>
        {r.gates.length ? (
          <div className="gates">
            {r.gates.map((g) => (
              <div className="gate" key={g.key}>
                <span className={`gi ${g.status}`} aria-label={g.status}>{g.status === "pass" ? "✓" : g.status === "fail" ? "✕" : "?"}</span>
                <div><strong>{g.label}.</strong> {g.detail}</div>
              </div>
            ))}
          </div>
        ) : (
          <p className="muted">The posting doesn't state a graduation window, GPA cutoff, sponsorship rule or degree limit.</p>
        )}
      </section>

      <Explanation a={a} writing={writing} aiOn={aiOn} onRewrite={summarize} />
      <ErrorText error={error} />

      <div className="grid-2">
        <section className="card">
          <div className="card-head"><h2>Score breakdown</h2><span className="hint">Fixed weights</span></div>
          <div className="meter-list">
            {r.parts.map((p) => (
              <div key={p.key} className="stack" style={{ gap: 4 }}>
                <MeterRow name={p.label} fraction={p.points / p.max} stacked figure={<><strong>{p.points}</strong> / {p.max}</>} />
                <span className="hint">{p.detail}</span>
              </div>
            ))}
          </div>
        </section>
        <SkillsCard required={r.skills.required} preferred={r.skills.preferred} onSave={rescore} />
      </div>

      <div className="grid-2">
        <section className="card">
          <div className="card-head"><h2>Your track record</h2><span className="hint">From your own applications</span></div>
          {r.history.family_applied ? (
            <p>
              In <strong>{r.history.family}</strong> roles, {r.history.family_forward} of {plural(r.history.family_applied, "application")}{" "}
              moved you forward ({r.history.family_forward_pct}%), and {r.history.family_heard} got any answer.
            </p>
          ) : (
            <p className="muted">No past applications for {r.history.family ? `${r.history.family} roles` : "roles like this"} yet.</p>
          )}
          {!!r.history.company_history?.length && (
            <div className="stack" style={{ gap: 8, marginTop: 12 }}>
              <h3>At {a.company} before</h3>
              {r.history.company_history.map((h) => (
                <div key={h.id} className="spread">
                  <span className="small">{h.role} · {shortDate(h.applied_on)}</span>
                  <StatusChip status={h.furthest} />
                </div>
              ))}
            </div>
          )}
        </section>
        <section className="card stack" style={{ gap: 12 }}>
          <div className="card-head" style={{ marginBottom: 0 }}><h2>Company selectivity</h2></div>
          <div className="segmented" role="group">
            {SELECTIVITY.slice(1).map((s) => (
              <button key={s.label} aria-pressed={r.selectivity === s.id} onClick={() => rescore({ selectivity: s.id! })}>{s.label}</button>
            ))}
          </div>
          <p className="hint">
            At very selective companies even a strong fit is a reach for most applicants, so the verdict drops a step.
          </p>
          <div className="divider" />
          <p className="hint">
            Read by {a.model === "rules" ? "built-in rules" : a.model}
            {req.min_gpa ? ` · GPA cutoff ${req.min_gpa.toFixed(1)}` : ""}
            {req.grad_earliest || req.grad_latest ? ` · graduation ${monthLabel(req.grad_earliest) || "…"} – ${monthLabel(req.grad_latest) || "…"}` : ""}
            {req.sponsorship !== "not_mentioned" ? ` · sponsorship ${req.sponsorship.replace("_", " ")}` : ""}
            {" · "}{shortDate(a.created_at)}
          </p>
          <div className="row">
            {a.application_id && <button className="btn small" onClick={() => go("applications", { open: a.application_id! })}>Open application</button>}
            <button className="btn danger small" onClick={async () => {
              if (!window.confirm("Delete this odds check?")) return;
              await api.deleteOdds(a.id);
              onDeleted();
            }}>Delete check</button>
          </div>
        </section>
      </div>
    </>
  );
}

function Explanation({ a, writing, aiOn, onRewrite }: { a: Analysis; writing: boolean; aiOn: boolean; onRewrite: () => void }) {
  const s = a.summary;
  return (
    <section className="card">
      <div className="card-head">
        <h2>The honest read</h2>
        <span className="hint">
          {s ? (s.by === "rules" ? "Written by built-in rules" : `Written by ${s.by} from the facts above`) : ""}
        </span>
      </div>
      {!s ? (
        <div className="stack" style={{ gap: 10 }}>
          <Spinner label={aiOn ? "Your local AI is writing this (10–30 s)" : "Writing"} />
          <div className="skeleton" /><div className="skeleton" style={{ width: "80%" }} />
        </div>
      ) : (
        <div className="grid-2" style={{ gap: 18 }}>
          <div className="stack" style={{ gap: 6 }}>
            <h3 style={{ color: "var(--good-ink)" }}>✓ In your favor</h3>
            <ul className="points">{s.strengths.map((x) => <li key={x}>{x}</li>)}</ul>
            <h3 style={{ color: "var(--bad-ink)", marginTop: 8 }}>✕ Against you</h3>
            <ul className="points">{s.gaps.map((x) => <li key={x}>{x}</li>)}</ul>
          </div>
          <div className="stack" style={{ gap: 6 }}>
            <h3>→ What to do</h3>
            <ul className="points">{s.next_steps.map((x) => <li key={x}>{x}</li>)}</ul>
            {s.note && <p className="hint">{s.note}</p>}
            {aiOn && <div><button className="btn small" style={{ marginTop: 8 }} onClick={onRewrite} disabled={writing}>{writing ? "Writing…" : "Rewrite"}</button></div>}
          </div>
        </div>
      )}
    </section>
  );
}

function SkillsCard({ required, preferred, onSave }: {
  required: SkillCheck[]; preferred: SkillCheck[];
  onSave: (body: { required_skills: string[]; preferred_skills: string[] }) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [req, setReq] = useState("");
  const [pref, setPref] = useState("");
  const start = () => {
    setReq(required.map((s) => s.name).join(", "));
    setPref(preferred.map((s) => s.name).join(", "));
    setEditing(true);
  };
  const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
  const chips = (list: SkillCheck[]) =>
    list.length ? (
      <div className="chips">
        {list.map((s) => (
          <span key={s.name} className={`chip ${s.have ? "have" : "missing"}`}>{s.have ? "✓" : "✕"} {s.name}</span>
        ))}
      </div>
    ) : <p className="hint">None listed.</p>;

  return (
    <section className="card">
      <div className="card-head">
        <h2>Skills they ask for</h2>
        {!editing && <button className="btn ghost small" onClick={start}>Correct the list</button>}
      </div>
      {editing ? (
        <div className="stack" style={{ gap: 10 }}>
          <label className="lbl">Required (comma separated)<textarea className="field" style={{ minHeight: 70 }} value={req} onChange={(e) => setReq(e.target.value)} /></label>
          <label className="lbl">Preferred<textarea className="field" style={{ minHeight: 60 }} value={pref} onChange={(e) => setPref(e.target.value)} /></label>
          <div className="row">
            <button className="btn primary small" onClick={async () => { await onSave({ required_skills: split(req), preferred_skills: split(pref) }); setEditing(false); }}>Rescore</button>
            <button className="btn ghost small" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </div>
      ) : (
        <div className="stack" style={{ gap: 12 }}>
          <div className="stack" style={{ gap: 6 }}><h3>Required</h3>{chips(required)}</div>
          <div className="stack" style={{ gap: 6 }}><h3>Preferred</h3>{chips(preferred)}</div>
          <p className="hint">✓ means your profile or resume shows it. Missing one you do have? Add it on the Resume page and rescore.</p>
        </div>
      )}
    </section>
  );
}
