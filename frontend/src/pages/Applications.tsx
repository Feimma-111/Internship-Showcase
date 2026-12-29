import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { PageProps } from "../App";
import { api, CLOSED, OPEN, rank, STATUS_LABELS, type Application, type Overview, type SimplifyStatus, type Status } from "../api";
import { AddSheet, AppSheet, GhostBadge } from "../components/AppSheet";
import { Board, isOpen, moved, shortPlace, useBoard } from "../components/Board";
import { ImportSheet } from "../components/ImportSheet";
import { PlaceFilter } from "../components/PlaceFilter";
import { TimelineView } from "../components/Timeline";
import { DueBadge, Empty, ErrorText, panelOpen, Segmented, StatusSelect, toast } from "../components/ui";
import { deadlineOf } from "../deadline";
import { ago, pct, shortDate } from "../format";
import { go, useAsync, useNow } from "../hooks";
import { Flip } from "../motion";
import { countPlaces, learnCities, placesOf } from "../places";
import { loadSession, saveSession, VIEWS, type Filter, type View } from "../session";
import { moveStatus } from "../status";

const FILTERS: { id: Filter; label: string; test: (a: Application) => boolean }[] = [
  { id: "all", label: "All", test: () => true },
  { id: "active", label: "Waiting", test: (a) => OPEN.includes(a.status) },
  { id: "wins", label: "Moved forward", test: (a) => rank(a.furthest) >= rank("oa") },
  { id: "closed", label: "Closed", test: (a) => CLOSED.includes(a.status) },
  { id: "saved", label: "Saved", test: (a) => a.status === "saved" },
];
const VIEW_OPTIONS = [{ id: "pipeline", label: "Pipeline" }, { id: "table", label: "Table" }, { id: "timeline", label: "Timeline" }] as const;
const DENSITY = [{ id: false, label: "Comfortable" }, { id: true, label: "Compact" }] as const;

export function Applications({ version, changed, params }: PageProps & { params: URLSearchParams }) {
  const apps = useAsync(api.applications, [version]);
  const simplify = useAsync(api.simplify, [version]);
  const overview = useAsync(api.overview, [version]);
  const [saved] = useState(loadSession);
  const [view, setView] = useState<View>(saved.view);
  const [filter, setFilter] = useState<Filter>(saved.filter);
  const [place, setPlace] = useState(saved.place);
  const [query, setQuery] = useState(saved.query);
  const [compact, setCompact] = useState(saved.compact);
  const [open, setOpen] = useState<number | null>(null);
  const [adding, setAdding] = useState(params.get("add") === "1");
  const [importing, setImporting] = useState(params.get("import") === "1");
  const search = useRef<HTMLInputElement>(null);
  const results = useRef<HTMLDivElement>(null);

  useEffect(() => saveSession({ view, filter, place, query, compact }), [view, filter, place, query, compact]);
  const clear = useCallback(() => { setFilter("all"); setPlace(""); setQuery(""); }, []);
  useEffect(() => {
    window.addEventListener("clearfilters", clear);
    return () => window.removeEventListener("clearfilters", clear);
  }, [clear]);

  useEffect(() => {
    if (params.get("import") === "1") setImporting(true);
    if (params.get("add") === "1") setAdding(true);
    const id = Number(params.get("open"));
    if (id) setOpen(id);
    const wanted = VIEWS.find((v) => v === params.get("view"));
    if (wanted) {
      setView(wanted);
      go("applications");
    }
  }, [params]);

  const closeSheet = (setter: (v: boolean) => void) => () => {
    setter(false);
    if (params.toString()) go("applications");
  };

  // Status changes show at once: ``early`` holds each changed application until the reloaded list has it.
  const [early, setEarly] = useState<Map<number, Application>>(new Map());
  const saving = useRef(new Map<number, number>());
  useEffect(() => {
    setEarly((e) => (e.size ? new Map([...e].filter(([id]) => saving.current.has(id))) : e));
  }, [apps.data]);
  const put = (a: Application) => setEarly((e) => new Map(e).set(a.id, a));

  const move = async (a: Application, status: Status, at?: { x: number; y: number }) => {
    if (status === a.status) return;
    put(moved(a, status, STATUS_LABELS[status]));
    saving.current.set(a.id, (saving.current.get(a.id) ?? 0) + 1);
    const settle = () => {
      const left = (saving.current.get(a.id) ?? 1) - 1;
      if (left > 0) saving.current.set(a.id, left);
      else saving.current.delete(a.id);
    };
    let settled = false;
    try {
      await moveStatus(a, status, (after) => {
        if (!settled) { settled = true; settle(); }
        put(after);
        changed();
      }, { at });
    } catch (err) {
      if (!settled) settle();
      put(a);
      toast(`Couldn't save: ${(err as Error).message}`, { icon: "alert" });
    }
  };

  const list = useMemo(() => (apps.data ?? []).map((a) => early.get(a.id) ?? a), [apps.data, early]);
  const { places, idsOf } = useMemo(() => {
    const cities = learnCities(list.map((a) => a.location));
    const found = new Map(list.map((a) => [a.id, placesOf(a.location, cities)]));
    return { places: countPlaces([...found.values()]), idsOf: new Map([...found].map(([id, ps]) => [id, ps.map((p) => p.id)])) };
  }, [list]);
  const activePlace = places.some((p) => p.id === place) ? place : "";   // it may be gone since last session

  const shown = useMemo(() => {
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const test = FILTERS.find((f) => f.id === filter)!.test;
    return list.filter((a) => {
      const text = `${a.company} ${a.role} ${a.location}`.toLowerCase();
      return test(a) && (!activePlace || idsOf.get(a.id)?.includes(activePlace)) && words.every((w) => text.includes(w));
    });
  }, [list, filter, query, activePlace, idsOf]);
  const board = useBoard(shown, move);

  // "/" goes to search; the down arrow goes from there into the results.
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest?.("input, textarea, select");
      if (e.key !== "/" || typing || panelOpen() || e.metaKey || e.ctrlKey) return;
      e.preventDefault();
      search.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const intoResults = (e: KeyboardEvent) => {
    if (e.key !== "ArrowDown") return;
    e.preventDefault();
    results.current?.querySelector<HTMLElement>("[data-nav]")?.focus();
  };
  const upAndDown = (e: KeyboardEvent) => {
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    const items = [...(results.current?.querySelectorAll<HTMLElement>("[data-nav]") ?? [])];
    const i = items.indexOf(e.target as HTMLElement);
    if (!step || i < 0 || view === "pipeline") return;   // the board has its own arrow keys
    e.preventDefault();
    if (i + step < 0) search.current?.focus();
    else items[i + step]?.focus();
  };

  const signature = view === "pipeline" ? board.signature : shown.map((a) => `${a.id}${a.status}`).join();
  return (
    <div className={`stack applications${compact ? " compact" : ""}`}>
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

      <ErrorText error={apps.error} />
      {apps.loading && !apps.data ? <Loading /> : !apps.data ? null : !list.length ? (
        <section className="card flush">
          <Empty title="No applications yet" icon="inbox">
            <p>Import a CSV (from Simplify or any spreadsheet), or add one by hand.</p>
            <div className="row">
              <button className="btn primary" onClick={() => setImporting(true)}>Import CSV</button>
              <button className="btn" onClick={() => setAdding(true)}>Add application</button>
            </div>
          </Empty>
        </section>
      ) : (
        <>
          {overview.data && <FunnelStrip counts={overview.data.counts} />}
          {view !== "timeline" && <NextUp apps={list} onOpen={setOpen} />}

          <div className="toolbar">
            <div className="spread">
              <Segmented label="View" options={VIEW_OPTIONS} value={view} onChange={setView} />
              <div className="row">
                {view !== "timeline" && <Segmented label="Density" options={DENSITY} value={compact} onChange={setCompact} />}
                <label className="search">
                  <input ref={search} className="field" placeholder="Search company, role or place" value={query}
                    onChange={(e) => setQuery(e.target.value)} onKeyDown={intoResults} aria-label="Search" />
                  <kbd>/</kbd>
                </label>
              </div>
            </div>
            <div className="spread">
              <Segmented label="Filter" className="segmented quiet" value={filter} onChange={setFilter}
                options={FILTERS.map((f) => ({ id: f.id, label: <>{f.label} <span className="mono">{list.filter(f.test).length}</span></> }))} />
              <PlaceFilter places={places} value={activePlace} onChange={setPlace} />
            </div>
          </div>

          <div ref={results} onKeyDown={upAndDown}>
            <Flip signature={signature} view={view}>
              {!shown.length ? (
                <section className="card flush">
                  <Empty title="Nothing matches" icon="search">
                    <p>No application fits these filters.</p>
                    <button className="btn" onClick={clear}>Clear filters</button>
                  </Empty>
                </section>
              ) : view === "pipeline" ? <Board board={board} onOpen={setOpen} />
                : view === "table" ? <Table apps={shown} onOpen={setOpen} onMove={move} />
                : <TimelineView apps={shown} onOpen={setOpen} />}
            </Flip>
          </div>
        </>
      )}

      {open !== null && (
        <AppSheet key={open} id={open} version={version} onChange={changed}
          onClose={() => { setOpen(null); if (params.get("open")) go("applications"); }} />
      )}
      {adding && <AddSheet onClose={closeSheet(setAdding)} onAdded={changed} />}
      {importing && <ImportSheet onClose={closeSheet(setImporting)} onDone={changed} />}
    </div>
  );
}

function Table({ apps, onOpen, onMove }: { apps: Application[]; onOpen: (id: number) => void; onMove: (a: Application, s: Status) => void }) {
  return (
    <section className="card flush">
      <div className="table-wrap">
        <table className="list">
          <thead>
            <tr><th>Company and role</th><th>Place</th><th>Status</th><th className="num">Applied</th><th className="num">Last news</th><th className="num">Deadline</th></tr>
          </thead>
          <tbody>
            {apps.map((a) => (
              <tr key={a.id} data-flip={a.id} data-nav onClick={() => onOpen(a.id)} tabIndex={0}
                onKeyDown={(e) => e.key === "Enter" && e.target === e.currentTarget && onOpen(a.id)}>
                <td className="job"><strong>{a.company}</strong><span className="role" title={a.role}>{a.role}</span></td>
                <td className="where" title={a.location}>{shortPlace(a.location)}</td>
                <td>
                  <div className="row" style={{ gap: 6 }}>
                    <StatusSelect status={a.status} label={`Status of ${a.company}, ${a.role}`} onPick={(s) => onMove(a, s)} />
                    {CLOSED.includes(a.status) && rank(a.furthest) >= rank("oa") && (
                      <span className="hint">after {a.furthest_label.toLowerCase()}</span>
                    )}
                    <GhostBadge app={a} />
                  </div>
                </td>
                <td className="num mono">{shortDate(a.applied_on)}</td>
                <td className="num mono muted">{a.status === "saved" ? "—" : ago(a.last_activity)}</td>
                <td className="num">{a.due_at && isOpen(a) ? <DueBadge due={a.due_at} /> : <span className="muted">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** How many applications made it to each stage, and the share of the stage before that did. */
function FunnelStrip({ counts: c }: { counts: Overview["counts"] }) {
  if (!c.applied) return null;
  const steps = [
    { label: "Applied", n: c.applied, of: 0, from: "" },
    { label: "Moved forward", n: c.forward, of: c.applied, from: "of applied" },
    { label: "Interview", n: c.interview, of: c.forward, from: "of those" },
    { label: "Offer", n: c.offer, of: c.interview, from: "of those" },
  ];
  return (
    <section className="funnel" aria-label="Funnel">
      {steps.map((s) => (
        <div key={s.label}>
          <span className="label">{s.label}</span>
          <span className="figures"><strong className="mono">{s.n}</strong>
            {s.of > 0 && <span className="muted small"><span className="mono">{pct(s.n, s.of)}%</span> {s.from}</span>}
          </span>
          <span className="bar" aria-hidden><i style={{ transform: `scaleX(${s.of ? s.n / s.of : s.from ? 0 : 1})` }} /></span>
        </div>
      ))}
    </section>
  );
}

/** Deadlines in the next two weeks, and any that slipped by in the last one. */
function NextUp({ apps, onOpen }: { apps: Application[]; onOpen: (id: number) => void }) {
  const now = useNow();
  const due = apps.filter((a) => a.due_at && isOpen(a)).map((a) => ({ a, d: deadlineOf(a.due_at!, now) }))
    .filter(({ d }) => d.hours > -7 * 24 && d.hours < 14 * 24).sort((x, y) => x.d.hours - y.d.hours);
  if (!due.length) return null;
  return (
    <section className="next-up" aria-label="Next deadlines">
      {due.slice(0, 4).map(({ a, d }) => (
        <button key={a.id} onClick={() => onOpen(a.id)} className={d.critical ? "critical" : undefined}>
          <span className="spread"><strong>{a.company}</strong><DueBadge due={a.due_at!} /></span>
          <span className="muted small">{a.status_label} · <span className="mono">{shortDate(a.due_at)}{a.due_at!.length > 10 && ` ${a.due_at!.slice(11)}`}</span></span>
          <span className="bar" aria-hidden><i style={{ transform: `scaleX(${d.fraction})` }} /></span>
        </button>
      ))}
    </section>
  );
}

const Loading = () => (
  <div className="board" role="status" aria-label="Loading">
    {[3, 4, 2, 2, 1, 3].map((n, i) => (
      <div className="column" key={i}>{Array.from({ length: n }, (_, j) => <div key={j} className="skeleton" style={{ height: 72 }} />)}</div>
    ))}
  </div>
);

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
