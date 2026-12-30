import { useEffect, useRef, useState } from "react";
import { api, type AdviceAction, type Reminder, type SimplifyStatus } from "../api";
import { shortDate } from "../format";
import { go } from "../hooks";
import { JobLinks, Sheet, toast } from "./ui";

const ICONS: Record<AdviceAction, string> = { follow_up: "✉", wait: "◷", reapply: "↻", let_go: "→" };
const ORDER: AdviceAction[] = ["follow_up", "reapply", "let_go"];
const SYNC_EVERY = 60_000;
const SHOW = 4;   // per group; the rest are on the Ghosted page

function plural(n: number, word: string) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function importLine(sync: SimplifyStatus): string {
  const r = sync.last!.result;
  const parts = [r.added && `${r.added} new`, r.updated && `${r.updated} updated`].filter(Boolean);
  return `${parts.join(", ") || "nothing changed"} from ${sync.last!.file}`;
}

/** When the app opens: bring in a new Simplify export from the watched
 *  folder, then pop up what's due (follow-ups, ones to let go) that you
 *  haven't seen yet. While the app stays open, new exports are picked up
 *  every minute and when you come back to the window. */
export function WhileAway({ onChanged }: { onChanged: () => void }) {
  const [imported, setImported] = useState<SimplifyStatus | null>(null);
  const [items, setItems] = useState<Reminder[]>([]);
  const [open, setOpen] = useState(false);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;   // once per visit, even in React's development double-run
    started.current = true;
    (async () => {
      const sync = await api.simplifySync().catch(() => null);
      if (sync?.imported) onChanged();
      if (sync?.error) toast(`Simplify import: ${sync.error}`);   // once per visit; Settings keeps showing it
      const due = await api.reminders().catch(() => null);
      const r = sync?.imported ? sync.last?.result : undefined;
      const news = r && r.added + r.updated > 0 ? sync : null;
      setImported(news);
      setItems(due?.items ?? []);
      if (news || due?.items.length) setOpen(true);
    })();
  }, [onChanged]);

  useEffect(() => {
    let busy = false;
    const check = async () => {
      if (busy) return;
      busy = true;
      const sync = await api.simplifySync().catch(() => null);
      busy = false;
      if (sync?.imported && sync.last) {
        toast(`Simplify: ${importLine(sync)}`);
        onChanged();
      }
    };
    const timer = window.setInterval(check, SYNC_EVERY);
    window.addEventListener("focus", check);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, [onChanged]);

  if (!open) return null;
  const later = () => setOpen(false);
  const gotIt = async () => {
    setOpen(false);
    if (items.length) await api.remindersSeen(items.map((i) => i.key)).catch(() => undefined);
  };
  const toGhosted = async () => {
    await gotIt();
    go("ghosted");
  };
  const groups = ORDER.map((action) => ({ action, rows: items.filter((i) => i.action === action) }))
    .filter((g) => g.rows.length);

  return (
    <Sheet center title="Since you last looked"
      subtitle={items.length ? `${plural(items.length, "application")} to deal with.` : undefined}
      onClose={later}>
      {imported?.last && (
        <section className="away-group">
          <h3>From Simplify</h3>
          <p className="small">
            Imported {importLine(imported)} (saved {shortDate(imported.last.saved_at)}).
          </p>
          {imported.last.result.changes.length > 0 && (
            <ul className="away-changes small">
              {imported.last.result.changes.slice(0, 6).map((c) => <li key={c}>{c}</li>)}
              {imported.last.result.changes.length > 6 && <li>and {imported.last.result.changes.length - 6} more</li>}
            </ul>
          )}
        </section>
      )}

      {groups.map(({ action, rows }) => (
        <section key={action} className="away-group">
          <h3>
            <span className={`advice-tag v-${action}`}><span className="glyph" aria-hidden>{ICONS[action]}</span>{rows[0].label}</span>
            <span className="muted small">{rows.length}</span>
          </h3>
          <ul className="away-list">
            {rows.slice(0, SHOW).map((r) => (
              <li key={r.key}>
                <strong>{r.company}</strong>
                <span className="small muted">{r.role}</span>
                <span className="small">{r.why}</span>
                <div className="row"><JobLinks links={r.links} /></div>
              </li>
            ))}
          </ul>
          {rows.length > SHOW && <p className="small muted">and {rows.length - SHOW} more on the Ghosted page</p>}
        </section>
      ))}

      <div className="row away-foot">
        {items.length > 0 && <button className="btn primary" onClick={toGhosted}>See what to do</button>}
        <button className="btn" onClick={gotIt}>Got it</button>
        {items.length > 0 && (
          <button className="btn ghost" onClick={later} title="Show these again next time you open the app">Remind me next time</button>
        )}
      </div>
    </Sheet>
  );
}
