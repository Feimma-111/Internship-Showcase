import { useEffect, useState } from "react";
import type { PageProps } from "../App";
import { api, type Settings as SettingsData } from "../api";
import { ErrorText, Spinner, toast } from "../components/ui";
import { aiPlace, shortDate } from "../format";
import { applyTheme, useAsync } from "../hooks";

export function Settings({ ai, refreshAI, changed }: PageProps) {
  const loaded = useAsync(api.settings, []);
  const [s, setS] = useState<SettingsData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    if (loaded.data) setS(loaded.data);
  }, [loaded.data]);

  const save = async (patch: Partial<SettingsData>, message = "Saved") => {
    setError(null);
    try {
      const next = await api.saveSettings(patch);
      setS(next);
      toast(message);
      if ("theme" in patch) applyTheme(next.theme);
      if ("ai_url" in patch || "ai_fallback" in patch || "ai_model" in patch) refreshAI();
      if ("ghost_days" in patch || "stall_days" in patch) changed();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const test = async () => {
    setTesting(true);
    refreshAI();
    window.setTimeout(() => setTesting(false), 3500);
  };

  if (!s) return loaded.error ? <ErrorText error={loaded.error} /> : <Spinner label="Loading" />;
  return (
    <div className="stack">
      <div className="page-head"><div><h1>Settings</h1></div></div>
      <ErrorText error={error} />

      <section className="card stack">
        <div className="card-head" style={{ marginBottom: 0 }}><h2>Local AI</h2>
          <span className="hint">Ollama on a computer you own; nothing goes to a cloud service</span></div>
        <div className={`banner ${ai?.on ? (ai.fallback ? "warn" : "") : "bad"}`}>
          {ai?.on
            ? ai.fallback
              ? `The AI at ${aiPlace(ai.configured_url)} isn't answering, so ${ai.model} on this computer is being used.`
              : `Connected to ${ai.model} at ${ai.url}.`
            : `Not connected: ${ai?.reason ?? "checking…"}`}
        </div>
        <AddressField value={s.ai_url} onSave={(ai_url) => save({ ai_url }, ai_url ? "AI address saved" : "AI turned off")} />
        <label className="row small" style={{ gap: 8, flexWrap: "nowrap", alignItems: "flex-start" }}>
          <input type="checkbox" checked={s.ai_fallback} onChange={(e) => save({ ai_fallback: e.target.checked })} />
          <span>If that address doesn't answer, use Ollama on this computer if it's installed</span>
        </label>
        <label className="lbl" style={{ maxWidth: 360 }}>
          Model
          <select className="field" value={s.ai_model} onChange={(e) => save({ ai_model: e.target.value }, "Model saved")}>
            <option value="">Automatic (first installed)</option>
            {s.ai_model && !ai?.models?.includes(s.ai_model) && <option value={s.ai_model}>{s.ai_model} (not on this host)</option>}
            {ai?.models?.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </label>
        <div className="row">
          <button className="btn" onClick={test} disabled={testing}>Test connection</button>
          {testing && <Spinner label="Checking" />}
        </div>
        <p className="hint">
          Ollama on this computer is <code>http://127.0.0.1:11434</code>. To use another machine you own, such as a
          desktop with a GPU: run <code>ollama pull qwen3:14b</code> there, set <code>OLLAMA_HOST</code> to an address
          this computer can reach (its home-network or Tailscale address), restart Ollama, and enter{" "}
          <code>http://that-address:11434</code> above.
        </p>
      </section>

      <SimplifySection s={s} save={save} changed={changed} />

      <section className="card stack">
        <h2>Ghost rules</h2>
        <div className="form-grid">
          <NumberSetting label="Ghosted after (days with no reply)" value={s.ghost_days} min={7} max={180}
            onSave={(ghost_days) => save({ ghost_days })} />
          <NumberSetting label="Stalled after an OA/interview (days)" value={s.stall_days} min={7} max={120}
            onSave={(stall_days) => save({ stall_days })} />
        </div>
        <p className="hint">The Ghosted page suggests a cutoff from how long companies have actually taken to answer you.</p>
      </section>

      <section className="card stack">
        <h2>Appearance</h2>
        <div className="segmented" role="group">
          {(["system", "light", "dark"] as const).map((t) => (
            <button key={t} aria-pressed={s.theme === t} onClick={() => save({ theme: t }, "Theme saved")}>
              {t[0].toUpperCase() + t.slice(1)}
            </button>
          ))}
        </div>
      </section>

      <section className="card stack">
        <h2>Your data</h2>
        <p className="small">
          Stored in one file on this computer: <code>{s.data_file}</code>.
          It's outside the project folder, so deleting or re-cloning the project can't touch it.
        </p>
      </section>
    </div>
  );
}

function AddressField({ value, onSave }: { value: string; onSave: (v: string) => void }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  return (
    <form className="row" style={{ flexWrap: "nowrap", maxWidth: 560 }} onSubmit={(e) => { e.preventDefault(); onSave(draft.trim()); }}>
      <label className="lbl" style={{ flex: 1 }}>
        Ollama address
        <input className="field" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="http://127.0.0.1:11434" />
      </label>
      <button className="btn" style={{ alignSelf: "flex-end" }} disabled={draft.trim() === value}>Save</button>
    </form>
  );
}

function NumberSetting({ label, value, min, max, onSave }: {
  label: string; value: number; min: number; max: number; onSave: (v: number) => void;
}) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);
  const n = Number(draft);
  const valid = Number.isInteger(n) && n >= min && n <= max;
  return (
    <label className="lbl">
      {label}
      <div className="row" style={{ flexWrap: "nowrap" }}>
        <input className="field" type="number" min={min} max={max} value={draft} onChange={(e) => setDraft(e.target.value)} />
        <button className="btn" disabled={!valid || n === value} onClick={() => onSave(n)}>Save</button>
      </div>
    </label>
  );
}

function SimplifySection({ s, save, changed }: {
  s: SettingsData; save: (patch: Partial<SettingsData>, message?: string) => Promise<void>; changed: () => void;
}) {
  const [version, setVersion] = useState(0);
  const status = useAsync(api.simplify, [version, s.simplify_folder, s.simplify_auto]);
  const [busy, setBusy] = useState(false);
  const [folder, setFolder] = useState(s.simplify_folder);
  useEffect(() => setFolder(s.simplify_folder), [s.simplify_folder]);

  const importNow = async () => {
    setBusy(true);
    try {
      const r = await api.simplifySync(true);
      if (r.error) toast(r.error);
      else if (r.imported && r.last) {
        toast(`Imported ${r.last.file}: ${r.last.result.added} new, ${r.last.result.updated} updated`);
        changed();
      } else toast("No Simplify export in that folder yet");
    } catch (err) {
      toast((err as Error).message);
    } finally {
      setBusy(false);
      setVersion((v) => v + 1);
    }
  };
  const st = status.data;
  return (
    <section className="card stack">
      <div className="card-head" style={{ marginBottom: 0 }}><h2>Simplify</h2>
        <a className="btn ghost small" href="https://simplify.jobs/tracker" target="_blank" rel="noreferrer">Open Simplify ↗</a></div>
      <label className="row small" style={{ gap: 8, flexWrap: "nowrap", alignItems: "flex-start" }}>
        <input type="checkbox" checked={s.simplify_auto}
          onChange={(e) => save({ simplify_auto: e.target.checked }, e.target.checked ? "Automatic import on" : "Automatic import off")} />
        <span>Import new Simplify exports from this folder by themselves: when the app opens, and every minute while it's open</span>
      </label>
      <form className="row" style={{ flexWrap: "nowrap", maxWidth: 560 }}
        onSubmit={(e) => { e.preventDefault(); save({ simplify_folder: folder.trim() }, "Folder saved"); }}>
        <label className="lbl" style={{ flex: 1 }}>
          Folder to watch
          <input className="field" value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="Your Downloads folder" />
        </label>
        <button className="btn" style={{ alignSelf: "flex-end" }} disabled={folder.trim() === s.simplify_folder}>Save</button>
      </form>
      {st?.error ? (
        <div className="banner bad">{st.error}.</div>
      ) : (
        <p className="small">
          {st?.last
            ? <>Last imported <strong>{st.last.file}</strong> on {shortDate(st.last.imported_at)}: {st.last.result.added} new,{" "}
              {st.last.result.updated} updated.</>
            : st?.found ? <>Found <strong>{st.found}</strong>, not imported yet.</> : "No Simplify export in this folder yet."}
        </p>
      )}
      <div className="row">
        <button className="btn" onClick={importNow} disabled={busy}>Import the newest export now</button>
        {busy && <Spinner label="Importing" />}
      </div>
      <p className="hint">
        In Simplify's Job Tracker, choose <strong>Export CSV</strong>. Files named like{" "}
        <code>Simplify_Tracked_Jobs_2026-12-01.csv</code> are picked up. Importing again never duplicates an application or
        undoes progress you recorded here.
      </p>
    </section>
  );
}
