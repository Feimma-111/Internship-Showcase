import { useState } from "react";
import type { PageProps } from "../App";
import { api, type AdviceAction, type GhostReport, type GhostRow } from "../api";
import { AppSheet } from "../components/AppSheet";
import { ErrorText, Kpi, Spinner, StatusChip, toast } from "../components/ui";
import { daysSince, plural, shortDate } from "../format";
import { useAsync } from "../hooks";

/** Each verdict's icon, so the advice never rests on color alone. */
const ICONS: Record<AdviceAction, string> = { follow_up: "✉", wait: "◷", reapply: "↻", let_go: "→" };
const LETTING_GO: AdviceAction[] = ["reapply", "let_go"];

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
      {flagged > 0 && <TodoSummary report={r} />}

      <AdviceSection
        title="Ghosted"
        hint={`Still at “Applied” with no reply for ${r.ghost_days}+ days`}
        rows={r.ghosted}
        onOpen={setOpen}
        onChanged={changed}
        empty="No one has left you hanging past the cutoff. 🎉"
      />
      <AdviceSection
        title="Stalled mid-process"
        hint={`Silent for ${r.stall_days}+ days after an assessment, screen or interview`}
        rows={r.stalled}
        onOpen={setOpen}
        onChanged={changed}
        empty="Nothing stalled after an assessment or interview."
      />
      <QuietSection rows={r.quiet} onOpen={setOpen} onChanged={changed} />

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

/** One line with how many of each verdict there are. */
function TodoSummary({ report }: { report: GhostReport }) {
  const t = report.todo;
  const parts: [AdviceAction, string][] = [
    ["follow_up", `Follow up with ${t.follow_up}`],
    ["wait", `Wait on ${t.wait}`],
    ["reapply", `Let go of ${t.reapply}, reapply next season`],
    ["let_go", `Let go of ${t.let_go}`],
  ];
  return (
    <div className="todo-strip" aria-label="What to do">
      <span className="todo-title">What to do</span>
      {parts.filter(([action]) => t[action] > 0).map(([action, text]) => (
        <span key={action} className={`advice-tag v-${action}`}>
          <span className="glyph" aria-hidden>{ICONS[action]}</span>{text}
        </span>
      ))}
    </div>
  );
}

function AdviceSection({ title, hint, rows, onOpen, onChanged, empty }: {
  title: string; hint: string; rows: GhostRow[]; onOpen: (id: number) => void; onChanged: () => void; empty: string;
}) {
  const letGo = rows.filter((r) => r.advice && LETTING_GO.includes(r.advice.action));
  const markGhosted = async (ids: number[]) => {
    const { marked } = await api.confirmGhosts(ids);
    toast(`${plural(marked, "application")} marked ghosted`);
    onChanged();
  };

  return (
    <section className="stack tight">
      <div className="spread">
        <div>
          <h2>{title} <span className="muted">· {rows.length}</span></h2>
          <p className="hint" style={{ marginTop: 2 }}>{hint}</p>
        </div>
        {letGo.length > 1 && (
          <button className="btn small" onClick={() => markGhosted(letGo.map((r) => r.id))}>
            Mark the {letGo.length} to let go as ghosted
          </button>
        )}
      </div>
      {!rows.length ? (
        <div className="card"><p className="muted">{empty}</p></div>
      ) : (
        <div className="advice-grid">
          {rows.map((r) => <AdviceCard key={r.id} row={r} onOpen={onOpen} onChanged={onChanged} onGhosted={markGhosted} />)}
        </div>
      )}
    </section>
  );
}

/** One ghosted or stalled application and what to do about it. */
function AdviceCard({ row: r, onOpen, onChanged, onGhosted }: {
  row: GhostRow; onOpen: (id: number) => void; onChanged: () => void; onGhosted: (ids: number[]) => void;
}) {
  const a = r.advice;
  if (!a) return null;
  const waitDays = a.wait_until ? Math.max(1, -(daysSince(a.wait_until) ?? 0)) : 0;

  const copy = async () => {
    if (!a.note) return;
    const ok = await copyText(a.note);
    toast(ok ? "Message copied. Fill in the [name] before sending." : "Couldn't copy. Open “See the message” and copy it from there.");
  };
  const snooze = async (days: number, message: string) => {
    await api.snooze(r.id, days);
    toast(message);
    onChanged();
  };
  const followedUp = async () => {
    await api.followedUp(r.id);
    toast(`${r.company}: follow-up noted. It's hidden for 10 days while they answer.`);
    onChanged();
  };

  const reply = <button className="btn ghost small" onClick={() => onOpen(r.id)}>Got a reply</button>;
  const ghost = (primary: boolean) => (
    <button className={`btn small${primary ? " primary" : " ghost"}`} onClick={() => onGhosted([r.id])}>Mark ghosted</button>
  );

  return (
    <article className="advice-card">
      <header className="advice-head">
        <button className="who" onClick={() => onOpen(r.id)} title="Open this application">
          <span className="co">{r.company}</span>
          <span className="role">{r.role}</span>
        </button>
        <div className="facts">
          <StatusChip status={r.status} />
          <span className="small"><strong>{r.days_silent}</strong> days silent</span>
        </div>
      </header>

      <div className={`advice-tag v-${a.action}`}>
        <span className="glyph" aria-hidden>{ICONS[a.action]}</span>{a.label}
      </div>
      <p className="why">{a.why.join(" ")}</p>
      <ol className="steps">{a.steps.map((step) => <li key={step}>{step}</li>)}</ol>
      {a.note && (
        <details className="note">
          <summary>See the message</summary>
          <pre>{a.note}</pre>
        </details>
      )}

      <div className="row advice-actions">
        {a.action === "follow_up" && (
          <>
            <button className="btn small primary" onClick={copy}>Copy message</button>
            <button className="btn small" onClick={followedUp}>I followed up</button>
            {reply}
            {ghost(false)}
          </>
        )}
        {a.action === "wait" && (
          <>
            <button className="btn small primary" onClick={() => snooze(waitDays, `${r.company}: hidden until ${shortDate(a.wait_until)}`)}>
              Wait until {shortDate(a.wait_until)}
            </button>
            {reply}
            {ghost(false)}
          </>
        )}
        {LETTING_GO.includes(a.action) && (
          <>
            {ghost(true)}
            {reply}
            <button className="btn ghost small" title="Hide for 2 weeks"
              onClick={() => snooze(14, `${r.company}: waiting 2 more weeks`)}>Still hopeful</button>
          </>
        )}
      </div>
    </article>
  );
}

/** Copy to the clipboard, falling back to the older select-and-copy way
 * where the clipboard API is blocked. */
async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const box = document.createElement("textarea");
    box.value = text;
    box.setAttribute("readonly", "");
    box.style.position = "fixed";
    box.style.opacity = "0";
    document.body.appendChild(box);
    box.select();
    try {
      return document.execCommand("copy");
    } catch {
      return false;
    } finally {
      box.remove();
    }
  }
}

function QuietSection({ rows, onOpen, onChanged }: { rows: GhostRow[]; onOpen: (id: number) => void; onChanged: () => void }) {
  return (
    <section className="card flush">
      <div style={{ padding: "16px 20px 6px" }}>
        <h2>Going quiet <span className="muted">· {rows.length}</span></h2>
        <p className="hint" style={{ marginTop: 2 }}>Halfway to the cutoff. Often a good time for a polite follow-up email</p>
      </div>
      {!rows.length ? (
        <p className="muted" style={{ padding: "6px 20px 18px" }}>Nothing going quiet.</p>
      ) : (
        <div className="table-wrap">
          <table className="list">
            <thead>
              <tr>
                <th>Company</th><th>Role</th><th>Stage</th><th className="num">Last news</th><th className="num">Silent</th><th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} onClick={() => onOpen(r.id)}>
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
