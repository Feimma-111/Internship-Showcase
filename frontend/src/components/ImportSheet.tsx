import { useState } from "react";
import { api, type ImportPreview, type ImportResult, type Mapping } from "../api";
import { plural } from "../format";
import { ErrorText, Sheet, Spinner, StatusChip, toast } from "./ui";

/** Importing Simplify's "Export CSV" (or any CSV with company and role columns). */
export function ImportSheet({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [text, setText] = useState<string | null>(null);
  const [fileName, setFileName] = useState("");
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async (content: string, mapping?: Mapping) => {
    setBusy(true);
    setError(null);
    try {
      setPreview(await api.importPreview(content, mapping));
      setText(content);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const pick = async (file: File | undefined) => {
    if (!file) return;
    setFileName(file.name);
    await load(await file.text());
  };

  const remap = (field: string, value: string) => {
    if (!preview || text === null) return;
    load(text, { ...preview.mapping, [field]: value === "" ? null : Number(value) });
  };

  const commit = async () => {
    if (!preview || text === null) return;
    setBusy(true);
    setError(null);
    try {
      const done = await api.importCommit(text, preview.mapping);
      setResult(done);
      toast(`Imported: ${done.added} new, ${done.updated} updated`);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      title="Import applications"
      subtitle="Pick a CSV with a company and a role column. From Simplify: open your Job Tracker and choose Export CSV. Importing a newer export later updates what changed."
      onClose={onClose}
      wide
    >
      {result ? (
        <div className="stack">
          <div className="banner">
            ✓ {plural(result.added, "new application")}, {result.updated} updated, {result.unchanged} unchanged
            {result.skipped.length > 0 && `, ${result.skipped.length} skipped`}.
          </div>
          {result.changes.length > 0 && (
            <div>
              <h3>Status changes</h3>
              <ul className="points">{result.changes.map((c) => <li key={c}>{c}</li>)}</ul>
            </div>
          )}
          {result.skipped.length > 0 && (
            <div>
              <h3>Skipped rows</h3>
              <ul className="points">{result.skipped.slice(0, 20).map((c) => <li key={c}>{c}</li>)}</ul>
            </div>
          )}
          <div><button className="btn primary" onClick={onClose}>Done</button></div>
        </div>
      ) : (
        <>
          <label className="dropzone">
            <input type="file" accept=".csv,text/csv,.tsv,.txt" className="sr-only" onChange={(e) => pick(e.target.files?.[0])} />
            <strong>{fileName || "Choose a CSV file"}</strong>
            <span className="hint">{fileName ? "Choose another file" : "Simplify export, or any spreadsheet saved as CSV"}</span>
          </label>
          {busy && <Spinner label="Reading the file" />}
          <ErrorText error={error} />
          {preview && (
            <>
              <div className="stack" style={{ gap: 10 }}>
                <div className="spread">
                  <h3>Which column is which?</h3>
                  <span className="hint">Guessed from the headers. Fix any that are wrong.</span>
                </div>
                <div className="form-grid">
                  {preview.fields.map((f) => (
                    <label className="lbl" key={f.key}>
                      {f.label}{(f.key === "company" || f.key === "role") && " *"}
                      <select className="field" value={preview.mapping[f.key] ?? ""} onChange={(e) => remap(f.key, e.target.value)}>
                        <option value="">— none —</option>
                        {preview.headers.map((h, i) => <option key={i} value={i}>{h || `Column ${i + 1}`}</option>)}
                      </select>
                    </label>
                  ))}
                </div>
              </div>

              {preview.statuses.length > 0 && (
                <div className="stack" style={{ gap: 8 }}>
                  <h3>How statuses will be read</h3>
                  <div className="chips">
                    {preview.statuses.map((s) => (
                      <span key={s.raw} className="chip" title={`${s.count} rows`}>
                        “{s.raw}” → {s.label}{!s.understood && " (not recognized)"}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              <div className="card flush">
                <div className="table-wrap">
                  <table className="list">
                    <thead><tr><th>Company</th><th>Role</th><th>Status</th><th>Applied</th></tr></thead>
                    <tbody>
                      {preview.sample.map((r) => (
                        <tr key={r.line} style={{ cursor: "default" }}>
                          <td className="co">{r.company || <span className="error-text">missing</span>}</td>
                          <td className="role">{r.role || <span className="error-text">missing</span>}</td>
                          <td><StatusChip status={r.status} /></td>
                          <td className="tabular">{r.applied_on ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              <p className="hint">
                Showing {Math.min(preview.sample.length, preview.rows)} of {preview.rows} rows.
                {preview.problems > 0 && ` ${plural(preview.problems, "row")} without a company or role will be skipped.`}
                {preview.missing_dates > 0 && ` ${plural(preview.missing_dates, "row")} without an application date will use today.`}
              </p>
              <div>
                <button className="btn primary" onClick={commit}
                  disabled={busy || preview.mapping.company == null || preview.mapping.role == null}>
                  Import {plural(preview.rows - preview.problems, "application")}
                </button>
              </div>
            </>
          )}
        </>
      )}
    </Sheet>
  );
}
