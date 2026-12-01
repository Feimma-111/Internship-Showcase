import { useEffect, useState, type DragEvent, type KeyboardEvent } from "react";
import type { PageProps } from "../App";
import { api, type Profile } from "../api";
import { ErrorText, Spinner, toast } from "../components/ui";
import { shortDate } from "../format";
import { useAsync } from "../hooks";

const DEGREES = [
  { id: "", label: "—" }, { id: "associate", label: "Associate" }, { id: "bachelor", label: "Bachelor's" },
  { id: "master", label: "Master's" }, { id: "phd", label: "PhD" },
];

export function Resume({ ai, version, changed }: PageProps) {
  const info = useAsync(api.resume, [version]);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [dirty, setDirty] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [useAI, setUseAI] = useState(true);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [text, setText] = useState<string | null>(null);

  useEffect(() => {
    if (info.data && !dirty) setProfile(info.data.profile);
  }, [info.data, dirty]);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    setError(null);
    setNote(null);
    try {
      const result = await api.uploadResume(file, useAI && !!ai?.on);
      setProfile(result.profile);
      setDirty(false);
      setNote(result.note ?? null);
      setText(null);
      toast("Resume read. Check the fields below");
      changed();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setUploading(false);
    }
  };

  const edit = (patch: Partial<Profile>) => {
    setProfile((p) => ({ ...(p ?? {}), ...patch }));
    setDirty(true);
  };

  const save = async () => {
    if (!profile) return;
    setError(null);
    try {
      const saved = await api.saveProfile({
        name: profile.name ?? null, school: profile.school ?? null, degree: profile.degree ?? "", major: profile.major ?? null,
        grad_month: profile.grad_month ?? "", gpa: profile.gpa ?? null, needs_sponsorship: profile.needs_sponsorship ?? null,
        skills: profile.skills ?? [], internships: profile.internships ?? 0, other_roles: profile.other_roles ?? 0,
        projects: profile.projects ?? 0, highlights: profile.highlights ?? [], target_roles: profile.target_roles ?? [],
      });
      setProfile(saved);
      setDirty(false);
      toast("Profile saved. Rescore past odds checks to use it");
      changed();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    upload(e.dataTransfer.files?.[0]);
  };

  const r = info.data?.resume;
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Resume</h1>
          <p>The odds check compares postings with this profile. It's read from your resume; correct anything it got wrong.</p>
        </div>
        {dirty && <button className="btn primary" onClick={save}>Save profile</button>}
      </div>

      <section className="card stack">
        <label className={`dropzone${over ? " over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)} onDrop={onDrop}>
          <input type="file" accept=".pdf,.docx,.txt,.md" className="sr-only" onChange={(e) => upload(e.target.files?.[0])} />
          <strong>{r ? "Upload a newer resume" : "Upload your resume"}</strong>
          <span className="hint">PDF, Word (.docx) or text. Drop it here or click. It stays on this computer.</span>
        </label>
        <div className="spread">
          <label className="row small" style={{ gap: 8 }}>
            <input type="checkbox" checked={useAI && !!ai?.on} disabled={!ai?.on} onChange={(e) => setUseAI(e.target.checked)} />
            {ai?.on ? `Read it with ${ai.model} (more accurate, ~30 s)` : "AI is off; built-in rules will read it"}
          </label>
          {r && (
            <span className="hint">
              {r.filename} · read by {r.parsed_by === "rules" ? "built-in rules" : r.parsed_by} · {shortDate(r.uploaded_at)}
              {" · "}
              <button className="btn ghost small" onClick={async () => setText(text ? null : (await api.resumeText()).text)}>
                {text ? "Hide text" : "Show extracted text"}
              </button>
            </span>
          )}
        </div>
        {uploading && <Spinner label="Reading your resume" />}
        {note && <div className="banner warn">{note}</div>}
        <ErrorText error={error} />
        {text && <pre className="card small" style={{ whiteSpace: "pre-wrap", maxHeight: 360, overflow: "auto", margin: 0 }}>{text}</pre>}
      </section>

      {profile && (
        <>
          <section className="card stack">
            <h2>About you</h2>
            <div className="form-grid">
              <label className="lbl">Name<input className="field" value={profile.name ?? ""} onChange={(e) => edit({ name: e.target.value })} /></label>
              <label className="lbl">School<input className="field" value={profile.school ?? ""} onChange={(e) => edit({ school: e.target.value })} /></label>
              <label className="lbl">
                Degree
                <select className="field" value={profile.degree ?? ""} onChange={(e) => edit({ degree: e.target.value || null })}>
                  {DEGREES.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
                </select>
              </label>
              <label className="lbl">Major<input className="field" value={profile.major ?? ""} onChange={(e) => edit({ major: e.target.value })} /></label>
              <label className="lbl">Graduation<input className="field" type="month" value={profile.grad_month ?? ""} onChange={(e) => edit({ grad_month: e.target.value || null })} /></label>
              <label className="lbl">GPA<input className="field" type="number" min={0} max={4} step={0.01} value={profile.gpa ?? ""}
                onChange={(e) => edit({ gpa: e.target.value === "" ? null : Number(e.target.value) })} placeholder="Not listed" /></label>
            </div>
            <div className="stack" style={{ gap: 6 }}>
              <span className="lbl">Will you need visa sponsorship?</span>
              <div className="segmented" role="group">
                {([[true, "Yes"], [false, "No"], [null, "Not set"]] as const).map(([value, label]) => (
                  <button key={label} aria-pressed={(profile.needs_sponsorship ?? null) === value}
                    onClick={() => edit({ needs_sponsorship: value })}>{label}</button>
                ))}
              </div>
              <span className="hint">Many postings won't sponsor. This is how the odds check knows whether that rules you out.</span>
            </div>
            <div className="form-grid">
              <label className="lbl">Internships / co-ops<input className="field" type="number" min={0} max={20} value={profile.internships ?? 0} onChange={(e) => edit({ internships: Number(e.target.value) })} /></label>
              <label className="lbl">Other roles (research, jobs, leadership)<input className="field" type="number" min={0} max={20} value={profile.other_roles ?? 0} onChange={(e) => edit({ other_roles: Number(e.target.value) })} /></label>
              <label className="lbl">Projects<input className="field" type="number" min={0} max={50} value={profile.projects ?? 0} onChange={(e) => edit({ projects: Number(e.target.value) })} /></label>
            </div>
          </section>

          <SkillsEditor skills={profile.skills ?? []} onChange={(skills) => edit({ skills })} />

          <div className="grid-2">
            <section className="card">
              <div className="card-head"><h2>Highlights</h2><span className="hint">Shown on your showcase</span></div>
              {profile.highlights?.length ? (
                <div className="stack" style={{ gap: 8 }}>
                  {profile.highlights.map((h) => (
                    <div key={h} className="spread" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}>
                      <span className="small">{h}</span>
                      <button className="btn ghost small" aria-label="Remove" onClick={() => edit({ highlights: profile.highlights!.filter((x) => x !== h) })}>✕</button>
                    </div>
                  ))}
                </div>
              ) : <p className="muted">Bullets with a measurable result (a number or percentage) show up here.</p>}
            </section>
            <section className="card">
              <div className="card-head"><h2>Experience</h2><span className="hint">As read from your resume</span></div>
              {profile.experiences?.length ? (
                <div className="stack" style={{ gap: 10 }}>
                  {profile.experiences.map((x) => (
                    <div key={`${x.title}-${x.organization}`} className="spread" style={{ alignItems: "flex-start" }}>
                      <div>
                        <div style={{ fontWeight: 650 }}>{x.title}</div>
                        <div className="hint">{x.organization} · {x.dates}</div>
                      </div>
                      {x.internship && <span className="badge good">Internship</span>}
                    </div>
                  ))}
                </div>
              ) : <p className="muted">Upload with the AI on to list each role. The counts above are what the score uses.</p>}
            </section>
          </div>
          {dirty && <div><button className="btn primary" onClick={save}>Save profile</button></div>}
        </>
      )}
    </div>
  );
}

function SkillsEditor({ skills, onChange }: { skills: string[]; onChange: (skills: string[]) => void }) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const names = draft.split(",").map((s) => s.trim()).filter(Boolean);
    const next = [...skills];
    for (const n of names) if (!next.some((s) => s.toLowerCase() === n.toLowerCase())) next.push(n);
    onChange(next);
    setDraft("");
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Enter") {
      e.preventDefault();
      add();
    }
  };
  return (
    <section className="card stack" style={{ gap: 12 }}>
      <div className="card-head" style={{ marginBottom: 0 }}>
        <h2>Skills <span className="muted">· {skills.length}</span></h2>
        <span className="hint">Skills you list here count even if your resume words them differently</span>
      </div>
      <div className="chips">
        {skills.map((s) => (
          <span key={s} className="chip on">
            {s}
            <button className="x" aria-label={`Remove ${s}`} onClick={() => onChange(skills.filter((x) => x !== s))}>×</button>
          </span>
        ))}
        {!skills.length && <span className="muted">None yet.</span>}
      </div>
      <div className="row" style={{ flexWrap: "nowrap" }}>
        <input className="field" placeholder="Add skills, e.g. Docker, REST APIs" value={draft}
          onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey} />
        <button className="btn" onClick={add} disabled={!draft.trim()}>Add</button>
      </div>
    </section>
  );
}
