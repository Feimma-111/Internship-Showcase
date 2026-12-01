import { useState } from "react";
import type { PageProps } from "../App";
import { api, type GhostReport, type GhostRow } from "../api";
import { AppSheet } from "../components/AppSheet";
import { ErrorText, Kpi, Spinner, StatusChip, toast } from "../components/ui";
import { plural, shortDate } from "../format";
import { useAsync } from "../hooks";

export function Ghosted({ version, changed }: PageProps) {
  const report = useAsync(api.ghosts, [version]);
  const [open, setOpen] = useState<number | null>(null);
  const r = report.data;

  if (!r) return report.error ? <ErrorText error={report.error} /> : <Spinner label="Loading" />;

  const flagged = r.ghosted.length + r.stalled.length;
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Ghosted</h1>
          <p>
            No news for {r.ghost_days} days after applying, or {r.stall_days} days after an assessment or interview,
            counts as ghosted. Change these in Settings.
          </p>
        </div>
      </div>

      <div className="kpis">
        <Kpi label="Look ghosted now" value={flagged} sub={r.quiet.length ? `${r.quiet.length} more going quiet` : "Nothing else going quiet"} hero />
        <Kpi label="Never answered" value={r.ghost_rate_pct === null ? "—" : `${r.ghost_rate_pct}%`}
          sub={r.judged ? `${r.never_answered} of ${plural(r.judged, "application")} older than ${r.ghost_days} days` : `None older than ${r.ghost_days} days yet`} />
        <Kpi label="Typical reply time" value={r.timing.median_days === undefined ? "—" : `${r.timing.median_days}d`}
          sub={r.timing.samples ? `Median of ${plural(r.timing.samples, "reply", "replies")} with real dates` : "No dated replies yet"} />
        <Kpi label="Marked ghosted" value={r.confirmed} sub="Closed by you" />
      </div>

      <TimingNote report={r} onSaved={changed} />

      <GhostSection
        title="Ghosted"
        hint={`Still at “Applied” with no reply for ${r.ghost_days}+ days`}
        rows={r.ghosted}
        onOpen={setOpen}
        onChanged={changed}
        empty="No one has left you hanging past the cutoff. 🎉"
      />
      <GhostSection
        title="Stalled mid-process"
        hint={`Silent for ${r.stall_days}+ days after an assessment, screen or interview`}
        rows={r.stalled}
        onOpen={setOpen}
        onChanged={changed}
        empty="Nothing stalled after an assessment or interview."
      />
      <GhostSection
        title="Going quiet"
        hint="Halfway to the cutoff. Often a good time for a polite follow-up email"
        rows={r.quiet}
        onOpen={setOpen}
        onChanged={changed}
        empty="Nothing going quiet."
        quiet
      />

      {open !== null && <AppSheet id={open} onClose={() => setOpen(null)} onChange={changed} />}
    </div>
  );
}

function TimingNote({ report, onSaved }: { report: GhostReport; onSaved: () => void }) {
  const t = report.timing;
  if (t.p90_days === undefined) {
    return (
      <div className="banner">
        Once 5 or more companies have answered you (with real dates), this page will show how long companies
        usually take to answer <em>you</em>, so you can tell a slow company from a ghost.
      </div>
    );
  }
  const suggest = Math.max(14, t.p90_days + 3);
  return (
    <div className="banner">
      <span>
        9 out of 10 answers you've received came within <strong>{t.p90_days} days</strong> of applying
        ({t.within_threshold_pct}% within your {report.ghost_days}-day cutoff). Past that point, more waiting rarely
        changes anything.
        {suggest < report.ghost_days - 4 && (
          <>
            {" "}
            <button className="btn small" style={{ marginLeft: 6 }} onClick={async () => {
              await api.saveSettings({ ghost_days: suggest });
              toast(`Ghost cutoff set to ${suggest} days`);
              onSaved();
            }}>Use {suggest} days as the cutoff</button>
          </>
        )}
      </span>
    </div>
  );
}

function GhostSection({ title, hint, rows, onOpen, onChanged, empty, quiet }: {
  title: string; hint: string; rows: GhostRow[]; onOpen: (id: number) => void; onChanged: () => void; empty: string;
  quiet?: boolean;
}) {
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const allPicked = rows.length > 0 && rows.every((r) => picked.has(r.id));

  const toggle = (id: number) => {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setPicked(next);
  };
  const markGhosted = async (ids: number[]) => {
    const { marked } = await api.confirmGhosts(ids);
    toast(`${plural(marked, "application")} marked ghosted`);
    setPicked(new Set());
    onChanged();
  };

  return (
    <section className="card flush">
      <div className="spread" style={{ padding: "16px 20px 6px" }}>
        <div>
          <h2>{title} <span className="muted">· {rows.length}</span></h2>
          <p className="hint" style={{ marginTop: 2 }}>{hint}</p>
        </div>
        {!quiet && rows.length > 0 && (
          <button className="btn small" disabled={!picked.size} onClick={() => markGhosted([...picked])}>
            Mark {picked.size || ""} as ghosted
          </button>
        )}
      </div>
      {!rows.length ? (
        <p className="muted" style={{ padding: "6px 20px 18px" }}>{empty}</p>
      ) : (
        <div className="table-wrap">
          <table className="list">
            <thead>
              <tr>
                {!quiet && (
                  <th style={{ width: 36 }}>
                    <input type="checkbox" aria-label="Select all" checked={allPicked}
                      onChange={() => setPicked(allPicked ? new Set() : new Set(rows.map((r) => r.id)))} />
                  </th>
                )}
                <th>Company</th><th>Role</th><th>Stage</th><th className="num">Last news</th><th className="num">Silent</th><th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} onClick={() => onOpen(r.id)}>
                  {!quiet && (
                    <td onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" aria-label={`Select ${r.company}`} checked={picked.has(r.id)} onChange={() => toggle(r.id)} />
                    </td>
                  )}
                  <td className="co">{r.company}</td>
                  <td className="role" title={r.role}>{r.role}</td>
                  <td><StatusChip status={r.status} /></td>
                  <td className="num muted">{shortDate(r.last_activity)}</td>
                  <td className="num"><strong>{r.days_silent}</strong> days</td>
                  <td className="num" onClick={(e) => e.stopPropagation()}>
                    <div className="row" style={{ justifyContent: "flex-end", gap: 4, flexWrap: "nowrap" }}>
                      <button className="btn ghost small" onClick={() => onOpen(r.id)}>Got a reply</button>
                      <button className="btn ghost small" title="Hide for 2 weeks" onClick={async () => {
                        await api.snooze(r.id, 14);
                        toast(`${r.company}: waiting 2 more weeks`);
                        onChanged();
                      }}>Still hopeful</button>
                      {!quiet && <button className="btn ghost small" onClick={() => markGhosted([r.id])}>Ghosted</button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

