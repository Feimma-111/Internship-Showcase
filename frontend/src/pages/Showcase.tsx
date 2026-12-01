import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { PageProps } from "../App";
import { api, rank, type Overview, type Row } from "../api";
import { ErrorText, Kpi, MeterRow, Spinner, StatusChip, toast } from "../components/ui";
import { monthLabel, pct, plural, shortDate } from "../format";
import { go, useAsync, useChartTheme } from "../hooks";

export function Showcase({ ai, version }: PageProps) {
  const overview = useAsync(api.overview, [version]);
  const data = overview.data;

  if (!data) return overview.error ? <ErrorText error={overview.error} /> : <Spinner label="Loading your showcase" />;
  if (!data.counts.applied) return <Welcome saved={data.saved} />;

  const c = data.counts;
  const p = data.profile;
  const who = p.name ? `${p.name.split(" ")[0]}'s internship season` : "Your internship season";
  return (
    <div className="stack">
      <section className="hero-card">
        <div className="spread" style={{ alignItems: "flex-start" }}>
          <div>
            <div className="eyebrow">
              {[p.school, p.major, p.grad_month && `Class of ${p.grad_month.slice(0, 4)}`].filter(Boolean).join(" · ") ||
                "Internship Showcase"}
            </div>
            <h1>{who}</h1>
            <p className="lede">
              {plural(c.applied, "application")} to {plural(data.companies, "company", "companies")}
              {data.first_applied && ` since ${monthLabel(data.first_applied.slice(0, 7))}`}.{" "}
              {c.forward > 0
                ? <>{plural(c.forward, "company", "companies")} moved you forward
                    {c.interview > 0 && <>, {plural(c.interview, "interview")}</>}
                    {c.offer > 0 && <>, and <strong>{plural(c.offer, "offer")}</strong></>}.</>
                : "No one has moved you past the application yet; every application still counts."}
            </p>
          </div>
          <button className="btn no-print" onClick={() => window.print()}>Print / save as PDF</button>
        </div>
      </section>

      <div className="kpis">
        <Kpi label="Applications sent" value={c.applied} sub={plural(data.companies, "company", "companies")} />
        <Kpi label="Heard back" value={c.heard} sub={`${pct(c.heard, c.applied)}% of applications`} />
        <Kpi label="Moved forward" value={c.forward} sub={`${pct(c.forward, c.applied)}% · OA, screen or interview`} hero />
        <Kpi label="Interviews" value={c.interview} sub={c.final ? plural(c.final, "final round") : "Interview or later"} />
        <Kpi label="Offers" value={c.offer} sub={c.offer ? "🎉" : "Still in play: " + data.active} />
      </div>

      <Wins wins={data.wins} />

      <div className="grid-3-1">
        <WeeklyChart weekly={data.weekly} />
        <section className="card">
          <div className="card-head"><h2>Funnel</h2><span className="hint">Share of applications</span></div>
          <div className="meter-list" style={{ gap: 14 }}>
            {data.funnel.map((f) => (
              <MeterRow key={f.key} name={f.label} fraction={f.count / c.applied} stacked
                figure={<><strong>{f.count}</strong> · {f.pct_of_applied ?? 0}%</>} />
            ))}
          </div>
        </section>
      </div>

      <div className="grid-2">
        <BragCard data={data} aiOn={!!ai?.on} onWritten={overview.reload} />
        <section className="card">
          <div className="card-head"><h2>Where you're landing</h2><span className="hint">Moved forward, by kind of role</span></div>
          <div className="meter-list">
            {data.families.map((f) => (
              <MeterRow key={f.family} name={f.family} fraction={f.forward_pct / 100}
                figure={<><strong>{f.forward}</strong> of {f.applied} · {f.forward_pct}%</>} />
            ))}
          </div>
          {data.ghosts.flagged > 0 && (
            <p className="hint" style={{ marginTop: 14 }}>
              {plural(data.ghosts.flagged, "application looks", "applications look")} ghosted.{" "}
              <a href="#/ghosted" className="no-print">Review them</a>
            </p>
          )}
        </section>
      </div>

      {!!p.highlights?.length && (
        <section className="card">
          <div className="card-head"><h2>Resume highlights</h2><span className="hint">Results with numbers, from your resume</span></div>
          <ul className="points">{p.highlights.map((h) => <li key={h}>{h}</li>)}</ul>
        </section>
      )}
    </div>
  );
}

function Welcome({ saved }: { saved: number }) {
  return (
    <div className="stack">
      <section className="hero-card">
        <div className="eyebrow">Internship Showcase</div>
        <h1>Let's show off your internship search</h1>
        <p className="lede">
          Bring in your applications and this page fills with your wins: every assessment, interview and offer, how
          far you've gotten, and how your search is going week by week.
          {saved > 0 && ` You have ${plural(saved, "saved posting")} but haven't marked any as applied yet.`}
        </p>
        <div className="row" style={{ marginTop: 16 }}>
          <button className="btn primary" onClick={() => go("applications", { import: 1 })}>Import from Simplify</button>
          <button className="btn" onClick={() => go("applications", { add: 1 })}>Add one by hand</button>
          <button className="btn ghost" onClick={() => go("resume")}>Upload your resume</button>
        </div>
      </section>
    </div>
  );
}

const STAGE_TITLES: Record<string, string> = {
  accepted: "Accepted", offer: "Offers", final: "Final rounds", interview: "Interviews", screen: "Recruiter screens",
  oa: "Online assessments",
};

function Wins({ wins }: { wins: Row[] }) {
  const groups = Object.keys(STAGE_TITLES)
    .map((stage) => ({ stage, rows: wins.filter((w) => w.furthest === stage) }))
    .filter((g) => g.rows.length);
  return (
    <section className="card">
      <div className="card-head">
        <h2>Wins</h2>
        <span className="hint">The furthest each application got, even if it ended later</span>
      </div>
      {!groups.length ? (
        <p className="muted">
          No assessments or interviews yet. They'll appear here the moment you mark one on the Applications page.
        </p>
      ) : (
        <div className="stack" style={{ gap: 14 }}>
          {groups.map((g) => (
            <div key={g.stage} className="stack" style={{ gap: 8 }}>
              <h3 className="muted small" style={{ textTransform: "uppercase", letterSpacing: "0.05em" }}>
                {STAGE_TITLES[g.stage]} · {g.rows.length}
              </h3>
              <div className="wins">
                {g.rows.map((w) => (
                  <div key={w.id} className={`win${rank(w.furthest) >= rank("offer") ? " top" : ""}`}>
                    <span className="co" title={w.company}>{w.company}</span>
                    <span className="role" title={w.role}>{w.role}</span>
                    <div className="spread">
                      <StatusChip status={w.furthest} />
                      <span className="hint">{shortDate(w.reached_on ?? w.applied_on)}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function WeeklyChart({ weekly }: { weekly: Overview["weekly"] }) {
  const t = useChartTheme();
  const totals = weekly.reduce(
    (acc, w) => ({ forward: acc.forward + w.forward, rejected: acc.rejected + w.rejected, none: acc.none + w.no_answer }),
    { forward: 0, rejected: 0, none: 0 },
  );
  const rows = weekly.map((w) => ({ ...w, label: shortDate(w.week) }));
  const series = [
    { key: "forward", name: "Moved forward", color: t.forward, total: totals.forward },
    { key: "rejected", name: "Rejected", color: t.rejected, total: totals.rejected },
    { key: "no_answer", name: "No answer", color: t.none, total: totals.none },
  ];
  return (
    <section className="card">
      <div className="card-head">
        <h2>Week by week</h2>
        <span className="hint">Last 16 weeks: applications sent each week, by how they turned out</span>
      </div>
      <div className="legend" style={{ marginBottom: 10 }}>
        {series.map((s) => (
          <span key={s.key}><i className="swatch" style={{ background: s.color }} />{s.name} · {s.total}</span>
        ))}
      </div>
      <div style={{ width: "100%", height: 240 }}>
        <ResponsiveContainer>
          <BarChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: -18 }} barCategoryGap="22%">
            <CartesianGrid vertical={false} stroke={t.grid} />
            <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: t.muted, fontSize: 12 }}
              interval="preserveStartEnd" minTickGap={18} />
            <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fill: t.muted, fontSize: 12 }} />
            <Tooltip cursor={{ fill: t.grid, opacity: 0.5 }} content={<WeekTip series={series} />} />
            {series.map((s, i) => (
              <Bar key={s.key} dataKey={s.key} name={s.name} stackId="a" fill={s.color} stroke={t.surface} strokeWidth={1.5}
                radius={i === series.length - 1 ? [4, 4, 0, 0] : 0} isAnimationActive={false} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}

interface TipProps {
  active?: boolean;
  payload?: { payload: Overview["weekly"][number] }[];
  series: { key: string; name: string; color: string }[];
}

function WeekTip({ active, payload, series }: TipProps) {
  if (!active || !payload?.length) return null;
  const week = payload[0].payload as unknown as Record<string, number | string>;
  const total = series.reduce((n, s) => n + Number(week[s.key]), 0);
  return (
    <div className="chart-tip">
      <div className="t">Week of {shortDate(String(week.week))}</div>
      {series.map((s) => (
        <div className="r" key={s.key}><i className="swatch" style={{ background: s.color }} />{s.name}<strong>{week[s.key]}</strong></div>
      ))}
      <div className="r">Sent<strong>{total}</strong></div>
    </div>
  );
}

function BragCard({ data, aiOn, onWritten }: { data: Overview; aiOn: boolean; onWritten: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const brag = data.brag;

  const write = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.writeBrag();
      onWritten();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const copy = async () => {
    if (!brag) return;
    const text = [brag.headline, brag.summary, ...brag.wins.map((w) => `• ${w}`)].filter(Boolean).join("\n");
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied");
    } catch {
      toast("Couldn't copy; select the text instead");
    }
  };

  return (
    <section className="card">
      <div className="card-head">
        <h2>Brag sheet</h2>
        <span className="hint">For LinkedIn, an advisor, or a recruiter chat</span>
      </div>
      {brag ? (
        <div className="stack" style={{ gap: 10 }}>
          <p style={{ fontWeight: 650 }}>{brag.headline}</p>
          {brag.summary && <p className="quote">{brag.summary}</p>}
          {brag.wins.length > 0 && <ul className="points">{brag.wins.map((w) => <li key={w}>{w}</li>)}</ul>}
          {brag.stale && <div className="banner warn">Your numbers changed since this was written.</div>}
          <p className="hint">Written by {brag.model} on {shortDate(brag.written_on)}. Numbers it made up are removed.</p>
        </div>
      ) : (
        <p className="muted">
          Your local AI can turn these numbers into a short write-up in your voice. It only uses the facts on this
          page, and any number it makes up is dropped.
        </p>
      )}
      <ErrorText error={error} />
      <div className="row no-print" style={{ marginTop: 12 }}>
        <button className="btn primary" onClick={write} disabled={busy || !aiOn}>
          {busy ? "Writing…" : brag ? "Rewrite" : "Write my brag sheet"}
        </button>
        {brag && <button className="btn" onClick={copy}>Copy</button>}
        {busy && <Spinner label="Takes 10–30 seconds" />}
        {!aiOn && <span className="hint">Needs the local AI (see Settings).</span>}
      </div>
    </section>
  );
}
