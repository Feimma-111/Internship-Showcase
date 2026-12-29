import { useState } from "react";
import { STATUS_LABELS, type Application, type Status } from "../api";
import { shortDate } from "../format";
import { isOpen } from "./Board";
import { DueBadge, StatusChip } from "./ui";

interface Entry { key: string; app: Application; date: string; status: Status; estimated: boolean; note: string }
const SHOW = 60;

function weekOf(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  const day = new Date(Date.UTC(y, m - 1, d));
  day.setUTCDate(day.getUTCDate() - ((day.getUTCDay() + 6) % 7));
  return day.toISOString().slice(0, 10);
}

/** Everything that happened, newest first by week, under what's coming up. */
export function TimelineView({ apps, onOpen }: { apps: Application[]; onOpen: (id: number) => void }) {
  const [limit, setLimit] = useState(SHOW);
  const due = apps.filter((a) => a.due_at && isOpen(a)).sort((a, b) => a.due_at!.localeCompare(b.due_at!));
  const entries: Entry[] = apps
    .flatMap((app) => app.events.map((e) => ({ key: `e${e.id}`, app, date: e.on_date, status: e.status, estimated: e.estimated, note: e.note })))
    .sort((a, b) => b.date.localeCompare(a.date) || b.key.localeCompare(a.key, undefined, { numeric: true }));
  const weeks = new Map<string, Entry[]>();
  for (const e of entries.slice(0, limit)) {
    const week = weekOf(e.date);
    weeks.set(week, [...(weeks.get(week) ?? []), e]);
  }

  return (
    <div className="weeks">
      {due.length > 0 && (
        <section className="week">
          <h3>Coming up</h3>
          <ul>
            {due.map((a) => (
              <li key={a.id}>
                <button data-flip={`d${a.id}`} data-nav className={`entry s-${a.status}`} onClick={() => onOpen(a.id)}>
                  <span className="mono when">{shortDate(a.due_at)}</span><i className="sdot" aria-hidden />
                  <span className="what"><strong>{a.company}</strong> <span className="muted">{a.role}</span></span>
                  <DueBadge due={a.due_at!} />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {[...weeks].map(([week, rows]) => (
        <section className="week" key={week}>
          <h3>Week of <span className="mono">{shortDate(week)}</span></h3>
          <ul>
            {rows.map((e) => (
              <li key={e.key}>
                <button data-flip={e.key} data-nav className={`entry s-${e.status}`} onClick={() => onOpen(e.app.id)}>
                  <span className="mono when" title={e.estimated ? "Date estimated at import" : undefined}>{e.estimated ? "~" : ""}{shortDate(e.date)}</span>
                  <i className="sdot" aria-hidden />
                  <span className="what">
                    <strong>{e.app.company}</strong> <span className="muted">{e.app.role}{e.note && ` · ${e.note}`}</span>
                  </span>
                  <StatusChip status={e.status} label={STATUS_LABELS[e.status]} />
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {entries.length > limit && (
        <button className="btn ghost small" onClick={() => setLimit(limit + 200)}>Show older ({entries.length - limit} more)</button>
      )}
    </div>
  );
}
