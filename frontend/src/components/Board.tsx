import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";
import type { Application, Status } from "../api";
import { shortDate, todayISO } from "../format";
import { animate, EASE, reducedMotion, TIME } from "../motion";
import { GhostBadge } from "./AppSheet";
import { DueBadge, Icon, StatusChip, type IconName } from "./ui";

/** The board groups the eleven statuses into six columns. ``drop`` is the status a card gets when it's dropped there. */
interface Column { id: string; label: string; statuses: Status[]; drop: Status; icon: IconName; empty: string }
export const COLUMNS: Column[] = [
  { id: "saved", label: "Saved", statuses: ["saved"], drop: "saved", icon: "bookmark", empty: "Postings to apply to" },
  { id: "applied", label: "Applied", statuses: ["applied"], drop: "applied", icon: "send", empty: "Sent, no answer yet" },
  { id: "oa", label: "OA", statuses: ["oa"], drop: "oa", icon: "code", empty: "Online assessments" },
  { id: "interview", label: "Interview", statuses: ["interview", "screen", "final"], drop: "interview", icon: "chat", empty: "Screens to final rounds" },
  { id: "offer", label: "Offer", statuses: ["offer", "accepted"], drop: "offer", icon: "trophy", empty: "It only takes one" },
  { id: "closed", label: "Closed", statuses: ["rejected", "ghosted", "withdrawn"], drop: "rejected", icon: "archive", empty: "Rejected, ghosted, withdrawn" },
];
const SHOW = 10;   // cards per column until you ask for the rest

const columnOf = (status: Status) => COLUMNS.find((c) => c.statuses.includes(status))!;

/** Soonest deadline first, then the latest news. */
function byUrgency(a: Application, b: Application): number {
  if (a.due_at || b.due_at) return (a.due_at ?? "9999").localeCompare(b.due_at ?? "9999");
  return (b.last_activity ?? "").localeCompare(a.last_activity ?? "") || b.id - a.id;
}

interface Drag { id: number; from: string; over: string }

export function useBoard(apps: Application[], onMove: (app: Application, status: Status, at?: { x: number; y: number }) => void) {
  const [drag, setDrag] = useState<Drag | null>(null);
  const [landing, setLanding] = useState<number | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const columns = COLUMNS.map((c) => {
    const cards = apps.filter((a) => (drag?.id === a.id ? drag.over : columnOf(a.status).id) === c.id).sort(byUrgency);
    if (drag && drag.over === c.id && drag.over !== drag.from) cards.sort((a, b) => Number(b.id === drag.id) - Number(a.id === drag.id));
    return { ...c, total: cards.length, cards: expanded.has(c.id) ? cards : cards.slice(0, SHOW) };
  });
  return {
    columns, drag, setDrag, landing, setLanding, onMove,
    expand: (id: string) => setExpanded((e) => new Set(e).add(id)),
    signature: columns.map((c) => `${c.id}:${c.cards.map((a) => a.id).join()}`).join("|"),
  };
}

export function Board({ board, onOpen }: { board: ReturnType<typeof useBoard>; onOpen: (id: number) => void }) {
  const { columns, drag, setDrag, landing, setLanding, onMove, expand } = board;
  const root = useRef<HTMLDivElement>(null);
  const justDragged = useRef(false);
  const refocus = useRef<number | null>(null);
  const stop = useRef<() => void>(() => {});
  useEffect(() => () => stop.current(), []);

  // A card moved with the keyboard keeps the focus in its new column.
  useEffect(() => {
    if (refocus.current === null) return;
    root.current?.querySelector<HTMLElement>(`[data-flip="${refocus.current}"]`)?.focus();
    refocus.current = null;
  });

  const startDrag = (e: ReactPointerEvent<HTMLElement>, app: Application) => {
    // On a touch screen a drag scrolls the page; there, change the status in the card's panel.
    if (e.button !== 0 || e.pointerType === "touch") return;
    const card = e.currentTarget;
    const start = { x: e.clientX, y: e.clientY };
    const from = columnOf(app.status).id;
    let over = from;
    let ghost: HTMLElement | null = null;
    let grab = { x: 0, y: 0 };

    const follow = (x: number, y: number) => { ghost!.style.transform = `translate(${x - grab.x}px, ${y - grab.y}px)`; };
    const move = (ev: PointerEvent) => {
      if (!ghost) {
        if (Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < 5) return;
        const box = card.getBoundingClientRect();
        grab = { x: start.x - box.left, y: start.y - box.top };
        ghost = document.createElement("div");
        ghost.className = "drag-ghost";
        ghost.style.width = `${box.width}px`;
        const copy = card.cloneNode(true) as HTMLElement;
        copy.removeAttribute("data-flip");
        copy.removeAttribute("tabindex");
        ghost.appendChild(copy);
        document.body.appendChild(ghost);
        document.body.classList.add("dragging");
        animate(copy, [{ transform: "none" }, { transform: "rotate(1.5deg) scale(1.02)" }], { duration: TIME.fast });
        setDrag({ id: app.id, from, over });
      }
      follow(ev.clientX, ev.clientY);
      const board = root.current;
      if (board && board.scrollWidth > board.clientWidth) {
        const edge = board.getBoundingClientRect();
        if (ev.clientX > edge.right - 40) board.scrollLeft += 14;
        else if (ev.clientX < edge.left + 40) board.scrollLeft -= 14;
      }
      const under = document.elementFromPoint(ev.clientX, ev.clientY)?.closest<HTMLElement>("[data-col]")?.dataset.col ?? from;
      if (under !== over) {
        over = under;
        setDrag({ id: app.id, from, over });
      }
    };
    const finish = (drop: boolean, x = 0, y = 0) => {
      stop.current();
      if (!ghost) return;
      const flying = ghost;
      justDragged.current = true;
      window.setTimeout(() => { justDragged.current = false; }, 0);
      setDrag(null);
      setLanding(app.id);
      if (drop && over !== from) onMove(app, COLUMNS.find((c) => c.id === over)!.drop, { x, y });
      // Once the card is in its place, fly the copy there and swap them.
      requestAnimationFrame(() => {
        const to = root.current?.querySelector(`[data-flip="${app.id}"]`)?.getBoundingClientRect();
        const done = () => { flying.remove(); setLanding(null); };
        if (!to || reducedMotion()) return done();
        const flight = flying.animate([{ transform: flying.style.transform }, { transform: `translate(${to.left}px, ${to.top}px)` }],
          { duration: TIME.base, easing: EASE.out, fill: "forwards" });
        flight.finished.then(done, done);
        window.setTimeout(done, 400);
      });
    };
    const up = (ev: PointerEvent) => finish(true, ev.clientX, ev.clientY);
    const cancel = () => finish(false);
    const key = (ev: globalThis.KeyboardEvent) => ev.key === "Escape" && finish(false);
    stop.current = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("keydown", key);
      document.body.classList.remove("dragging");
      stop.current = () => {};
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("keydown", key);
  };

  const onKey = (e: KeyboardEvent<HTMLElement>, app: Application, col: number) => {
    if (e.target !== e.currentTarget) return;
    const side = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onOpen(app.id);
    } else if (side && e.shiftKey) {
      e.preventDefault();
      const to = COLUMNS[col + side];
      if (!to) return;
      const box = e.currentTarget.getBoundingClientRect();
      refocus.current = app.id;
      onMove(app, to.drop, { x: box.left + box.width / 2, y: box.top });
    } else if (side || e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const cards = (i: number) => [...(root.current?.querySelectorAll<HTMLElement>(`[data-col="${COLUMNS[i].id}"] [data-flip]`) ?? [])];
      const row = cards(col).indexOf(e.currentTarget);
      if (!side) cards(col)[row + (e.key === "ArrowDown" ? 1 : -1)]?.focus();
      else for (let i = col + side; COLUMNS[i]; i += side) {
        const next = cards(i);
        if (next.length) { next[Math.min(row, next.length - 1)].focus(); break; }
      }
    }
  };

  return (
    <div className="board" ref={root}>
      {columns.map((c, col) => (
        <section key={c.id} data-col={c.id} aria-label={c.label}
          className={`column s-${c.drop}${drag && drag.over === c.id ? " over" : ""}`}>
          <header><i className="sdot" aria-hidden />{c.label}<span className="mono">{c.total}</span></header>
          {drag?.over === c.id && drag.from !== c.id && c.id === "closed" && <p className="drop-hint">Drop to mark rejected</p>}
          {c.cards.map((a) => (
            <article key={a.id} data-flip={a.id} data-nav role="button" tabIndex={0}
              aria-label={`${a.company}, ${a.role}, ${a.status_label}`} aria-keyshortcuts="Shift+ArrowLeft Shift+ArrowRight"
              className={`app-card${drag?.id === a.id || landing === a.id ? " placeholder" : ""}`}
              onPointerDown={(e) => startDrag(e, a)} onKeyDown={(e) => onKey(e, a, col)}
              onClick={() => { if (!justDragged.current) onOpen(a.id); }}>
              <strong title={a.company}>{a.company}</strong>
              <span className="role" title={a.role}>{a.role}</span>
              <span className="meta">
                {a.location && <span className="where" title={a.location}>{shortPlace(a.location)}</span>}
                <span className="mono">{a.status === "saved" ? "" : shortDate(a.last_activity)}</span>
              </span>
              {(a.due_at || a.ghost || c.statuses.length > 1) && (
                <span className="tags">
                  {c.statuses.length > 1 && <StatusChip status={a.status} />}
                  {a.due_at && isOpen(a) && <DueBadge due={a.due_at} />}
                  <GhostBadge app={a} />
                </span>
              )}
            </article>
          ))}
          {c.total > c.cards.length && (
            <button className="btn ghost small" onClick={() => expand(c.id)}>Show {c.total - c.cards.length} more</button>
          )}
          {!c.total && <div className="column-empty"><Icon name={c.icon} /><span>{c.empty}</span></div>}
        </section>
      ))}
    </div>
  );
}

/** A deadline only counts while there's something left to do about it. */
export const isOpen = (a: Application) => !["rejected", "withdrawn", "ghosted", "accepted"].includes(a.status);

/** "Austin, TX +3" for a posting with four offices. */
export function shortPlace(location: string): string {
  const all = location.split("|").map((l) => l.trim().replace(/, (USA|United States)$/, "")).filter(Boolean);
  return all.length > 1 ? `${all[0]} +${all.length - 1}` : all[0] ?? "";
}

/** How an application looks the moment its status changes, before the server answers. */
export const moved = (a: Application, status: Status, label: string): Application =>
  ({ ...a, status, status_label: label, last_activity: status === "saved" ? a.last_activity : todayISO(), ghost: null });
