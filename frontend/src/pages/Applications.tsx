import { useEffect, useMemo, useState } from "react";
import type { PageProps } from "../App";
import { api, CLOSED, OPEN, rank, type Application, type SimplifyStatus } from "../api";
import { AddSheet, AppSheet, GhostBadge } from "../components/AppSheet";
import { ImportSheet } from "../components/ImportSheet";
import { Empty, ErrorText, Spinner, StatusChip } from "../components/ui";
import { ago, shortDate } from "../format";
import { go, useAsync } from "../hooks";

type Filter = "all" | "active" | "wins" | "closed" | "saved";
const FILTERS: { id: Filter; label: string; test: (a: Application) => boolean }[] = [
  { id: "all", label: "All", test: (a) => a.status !== "saved" },
  { id: "active", label: "Waiting", test: (a) => OPEN.includes(a.status) },
  { id: "wins", label: "Moved forward", test: (a) => rank(a.furthest) >= rank("oa") },
  { id: "closed", label: "Closed", test: (a) => CLOSED.includes(a.status) },
  { id: "saved", label: "Saved", test: (a) => a.status === "saved" },
];

export function Applications({ version, changed, params }: PageProps & { params: URLSearchParams }) {
  const apps = useAsync(api.applications, [version]);
  const simplify = useAsync(api.simplify, [version]);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [adding, setAdding] = useState(params.get("add") === "1");
  const [importing, setImporting] = useState(params.get("import") === "1");

  useEffect(() => {
    if (params.get("import") === "1") setImporting(true);
    if (params.get("add") === "1") setAdding(true);
    const id = Number(params.get("open"));
    if (id) setOpen(id);
  }, [params]);

  const closeSheet = (setter: (v: boolean) => void) => () => {
    setter(false);
    if (params.toString()) go("applications");
  };

  const list = apps.data ?? [];
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    const test = FILTERS.find((f) => f.id === filter)!.test;
    return list.filter((a) => test(a) && (!q || `${a.company} ${a.role} ${a.location}`.toLowerCase().includes(q)));
  }, [list, filter, query]);

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Applications</h1>
          <SimplifyLine status={simplify.data} />
        </div>
        <div className="row">
          <a className="btn ghost" href="https://simplify.jobs/tracker" target="_blank" rel="noreferrer">Open Simplify ↗</a>
          <button className="btn" onClick={() => setImporting(true)}>Import CSV</button>
          <button className="btn primary" onClick={() => setAdding(true)}>Add application</button>
        </div>
      </div>

      <div className="spread">
        <div className="segmented" role="group" aria-label="Filter">
          {FILTERS.map((f) => (
            <button key={f.id} aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>
              {f.label} <span className="muted">{list.filter(f.test).length}</span>
            </button>
          ))}
        </div>
        <input className="field" style={{ maxWidth: 260 }} placeholder="Search company or role" value={query}
          onChange={(e) => setQuery(e.target.value)} aria-label="Search" />
      </div>

      <ErrorText error={apps.error} />
      <section className="card flush">
        {apps.loading && !apps.data ? (
          <div style={{ padding: 20 }}><Spinner label="Loading" /></div>
        ) : !list.length ? (
          <Empty title="No applications yet">
            <p>Import a CSV (from Simplify or any spreadsheet), or add one by hand.</p>
            <div className="row">
              <button className="btn primary" onClick={() => setImporting(true)}>Import CSV</button>
              <button className="btn" onClick={() => setAdding(true)}>Add application</button>
            </div>
          </Empty>
        ) : !shown.length ? (
          <Empty title="Nothing matches" />
        ) : (
          <div className="table-wrap">
            <table className="list">
              <thead>
                <tr><th>Company</th><th>Role</th><th>Status</th><th className="num">Applied</th><th className="num">Last news</th><th /></tr>
              </thead>
              <tbody>
                {shown.map((a) => (
                  <tr key={a.id} onClick={() => setOpen(a.id)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setOpen(a.id)}>
                    <td className="co">{a.company}</td>
                    <td className="role" title={a.role}>{a.role}</td>
                    <td>
                      <div className="row" style={{ gap: 6 }}>
                        <StatusChip status={a.status} />
                        {CLOSED.includes(a.status) && rank(a.furthest) >= rank("oa") && (
                          <span className="hint">after {a.furthest_label.toLowerCase()}</span>
                        )}
                      </div>
                    </td>
                    <td className="num">{shortDate(a.applied_on)}</td>
                    <td className="num muted">{a.status === "saved" ? "—" : ago(a.last_activity)}</td>
                    <td className="num"><GhostBadge app={a} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {open !== null && <AppSheet id={open} onClose={() => { setOpen(null); if (params.get("open")) go("applications"); }} onChange={changed} />}
      {adding && <AddSheet onClose={closeSheet(setAdding)} onAdded={changed} />}
      {importing && <ImportSheet onClose={closeSheet(setImporting)} onDone={changed} />}
    </div>
  );
}

/** How applications get here from Simplify. */
function SimplifyLine({ status }: { status: SimplifyStatus | undefined }) {
  const folder = status?.folder.split(/[\\/]/).filter(Boolean).pop() ?? "Downloads";
  if (!status?.enabled) {
    return <p>Track applications here, or keep using Simplify or a spreadsheet and import its CSV whenever you want this page up to date.</p>;
  }
  return (
    <p>
      In Simplify, choose <strong>Export CSV</strong>: the file it saves to {folder} is imported automatically.
      {status.last && <> Last import: {status.last.file}, {shortDate(status.last.imported_at)}.</>}
      {status.error && <span style={{ color: "var(--bad-ink)" }}> {status.error}.</span>}
    </p>
  );
}
