import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { STATUSES, STATUS_LABELS, type Links, type Status } from "../api";
import { deadlineOf } from "../deadline";
import { useNow } from "../hooks";
import { SlideMark, useLeave, useSlideMark } from "../motion";

/** A status as a dot plus its name, so color never carries it alone. */
export function StatusChip({ status, label }: { status: Status; label?: string }) {
  return <span className={`status s-${status}`}><i className="sdot" aria-hidden />{label ?? STATUS_LABELS[status]}</span>;
}

/** A status pill you can change in place. The browser's own menu does the picking, so it works with the keyboard
 *  and on a phone. */
export function StatusSelect({ status, onPick, label }: { status: Status; onPick: (s: Status) => void; label: string }) {
  return (
    <span className={`status pick s-${status}`} onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <i className="sdot" aria-hidden />{STATUS_LABELS[status]}
      <svg className="caret" width="8" height="8" viewBox="0 0 8 8" aria-hidden><path d="M1 2.5 4 5.5 7 2.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" /></svg>
      <select value={status} aria-label={label} onChange={(e) => onPick(e.target.value as Status)}>
        {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}
      </select>
    </span>
  );
}

/** Time left until a deadline. Under 48 hours it gets a slowly breathing dot. */
export function DueBadge({ due }: { due: string }) {
  const d = deadlineOf(due, useNow());
  return (
    <span className={`due${d.critical ? " critical" : ""}${d.overdue ? " over" : ""}`} title={`Deadline ${due.replace("T", ", ")}`}>
      <i className="due-dot" aria-hidden />{d.label}<span className="sr-only">{d.overdue ? " (deadline passed)" : " until the deadline"}</span>
    </span>
  );
}

/** Buttons where one is on, with a highlight that slides to it. */
export function Segmented<T extends string | number | boolean | null>({ options, value, onChange, label, className = "segmented" }: {
  options: readonly { id: T; label: ReactNode; title?: string }[]; value: T; onChange: (v: T) => void; label: string; className?: string;
}) {
  const group = useSlideMark<HTMLDivElement>();
  return (
    <div className={className} role="group" aria-label={label} ref={group}>
      <SlideMark />
      {options.map((o) => (
        <button type="button" key={String(o.id)} aria-pressed={o.id === value} title={o.title} onClick={() => onChange(o.id)}>{o.label}</button>
      ))}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="row" role="status">
      <span className="spinner" />
      {label && <span className="muted small">{label}</span>}
    </span>
  );
}

export function Kpi({ label, value, sub, hero }: { label: string; value: ReactNode; sub?: ReactNode; hero?: boolean }) {
  return (
    <div className={`kpi${hero ? " hero" : ""}`}>
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {sub !== undefined && <div className="sub">{sub}</div>}
    </div>
  );
}

/** One row of a meter list: a name, a bar, and its figure. */
export function MeterRow({ name, fraction, figure, gray, stacked }: {
  name: string; fraction: number; figure: ReactNode; gray?: boolean; stacked?: boolean;
}) {
  const width = Math.max(0, Math.min(1, fraction)) * 100;
  return (
    <div className={`meter-row${stacked ? " stacked" : ""}`}>
      <span className="name" title={name}>{name}</span>
      <span className={`meter${gray ? " gray" : ""}`} aria-hidden>
        {width > 0 && <span key={Math.round(width)} style={{ width: `${width}%` }} />}
      </span>
      <span className="fig">{figure}</span>
    </div>
  );
}

export type IconName = "inbox" | "search" | "calendar" | "check" | "restore" | "bookmark" | "send" | "code" | "chat" | "trophy" | "archive" | "alert";
const ICONS: Record<IconName, string> = {
  inbox: "M4 13l2.5-7h11L20 13v5H4zM4 13h5l1 2h4l1-2h5",
  search: "M10.5 17a6.5 6.5 0 1 1 0-13 6.5 6.5 0 0 1 0 13zM15.5 15.5 20 20",
  calendar: "M5 6h14v13H5zM5 10h14M9 3.5V7M15 3.5V7",
  check: "M5 12.5l4.5 4.5L19 7.5",
  restore: "M4.5 12a7.5 7.5 0 1 0 2.4-5.5M4.5 4.5v3.8h3.8M12 8v4.3l2.8 1.7",
  bookmark: "M7 4h10v16l-5-4-5 4z",
  send: "M20 4 10 14M20 4l-6 16-4-6-6-4z",
  code: "M9 8l-4 4 4 4M15 8l4 4-4 4",
  chat: "M4 5h16v11H11l-4 3.5V16H4z",
  trophy: "M8 4h8v5a4 4 0 0 1-8 0zM8 5.5H5c0 3 1.2 4.5 3.3 4.6M16 5.5h3c0 3-1.2 4.5-3.3 4.6M12 13v4M8.5 20h7M12 17c-1.5 0-2.5 1-2.5 3h5c0-2-1-3-2.5-3z",
  archive: "M4 5h16v4H4zM5.5 9v10h13V9M10 13h4",
  alert: "M12 4.5 21 19.5H3zM12 10.5v4M12 17v.1",
};
export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={ICONS[name]} /></svg>
  );
}

export function Empty({ title, icon, children }: { title: string; icon?: IconName; children?: ReactNode }) {
  return (
    <div className="empty">
      {icon && <span className="empty-icon"><Icon name={icon} size={22} /></span>}
      <h3>{title}</h3>
      {children}
    </div>
  );
}

// Open panels, newest last: Escape and Tab only act on the one in front.
const openPanels: object[] = [];
const FOCUSABLE = 'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]';

/** Keyboard behavior every panel over the page shares: Escape closes it, Tab stays inside it, and closing it puts
 *  the focus back where it was without scrolling the page. */
export function usePanel(ref: RefObject<HTMLElement | null>, onClose: () => void) {
  const close = useRef(onClose);
  close.current = onClose;
  // Read while rendering: by the time effects run, an autoFocus field inside already has the focus.
  const [before] = useState(() => document.activeElement as HTMLElement | null);
  useLayoutEffect(() => {
    const me = {};
    openPanels.push(me);
    const box = ref.current;
    if (box && !box.contains(document.activeElement)) box.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      if (openPanels[openPanels.length - 1] !== me || !box) return;
      if (e.key === "Escape") {
        e.preventDefault();
        close.current();
      } else if (e.key === "Tab") {
        const all = [...box.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.offsetParent !== null);
        const first = all[0];
        const last = all[all.length - 1];
        const at = document.activeElement;
        if (!first) e.preventDefault();
        else if (e.shiftKey ? at === first || at === box : at === last) {
          e.preventDefault();
          (e.shiftKey ? last : first).focus();
        } else if (!box.contains(at)) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      openPanels.splice(openPanels.indexOf(me), 1);
      if (before?.isConnected) before.focus({ preventScroll: true });
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}
export const panelOpen = () => openPanels.length > 0;

/** A panel over the page: from the right by default (from the bottom on a phone), or centered as a pop-up. */
export function Sheet({ title, subtitle, onClose, wide, center, children }: {
  title: ReactNode; subtitle?: ReactNode; onClose: () => void; wide?: boolean; center?: boolean; children: ReactNode;
}) {
  const backdrop = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  usePanel(panel, onClose);
  useLeave(backdrop, {
    selector: ".sheet",
    to: () => center ? "scale(0.98)" : window.matchMedia("(max-width: 640px)").matches ? "translateY(40px)" : "translateX(40px)",
  });
  return createPortal(
    <div ref={backdrop} className={`sheet-backdrop${center ? " center" : ""}`} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={panel} tabIndex={-1} className={`sheet${wide ? " wide" : ""}${center ? " popup" : ""}`} role="dialog" aria-modal="true"
        aria-label={typeof title === "string" ? title : undefined}>
        <div className="sheet-head">
          <div>
            <h2>{title}</h2>
            {subtitle && <p className="muted small" style={{ marginTop: 4 }}>{subtitle}</p>}
          </div>
          <button className="btn ghost small" onClick={onClose} aria-label="Close">✕</button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

// Short messages at the bottom of the screen ("Saved", "3 marked ghosted"), with an optional button such as Undo.
interface ToastOptions { action?: { label: string; run: () => void }; icon?: IconName }
interface ToastItem extends ToastOptions { id: number; message: string }
let showToast: (message: string, options?: ToastOptions) => void = () => {};
export const toast = (message: string, options?: ToastOptions) => showToast(message, options);

export function ToastHost() {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);
  const drop = (id: number) => setItems((all) => all.filter((t) => t.id !== id));
  useEffect(() => {
    showToast = (message, options) => {
      const id = next.current++;
      setItems((all) => [...all.slice(-2), { id, message, ...options }]);
    };
    return () => { showToast = () => {}; };
  }, []);
  return createPortal(
    <div className="toasts" role="status" aria-live="polite">
      {items.map((t) => <ToastLine key={t.id} item={t} onDone={() => drop(t.id)} />)}
    </div>,
    document.body,
  );
}

function ToastLine({ item, onDone }: { item: ToastItem; onDone: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [held, setHeld] = useState(false);   // stays while you're pointing at it or have tabbed to it
  useLeave(ref);
  useEffect(() => {
    if (held) return;
    const timer = window.setTimeout(onDone, item.action ? 7000 : 3200);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [held]);
  return (
    <div className="toast" ref={ref} onMouseEnter={() => setHeld(true)} onMouseLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)} onBlur={() => setHeld(false)}>
      <span className="toast-icon"><Icon name={item.icon ?? "check"} size={14} /></span>
      <span>{item.message}</span>
      {item.action && <button onClick={() => { item.action!.run(); onDone(); }}>{item.action.label}</button>}
    </div>
  );
}

export function ErrorText({ error }: { error?: string | null }) {
  return error ? <p className="error-text" role="alert">{error}</p> : null;
}

/** Copy to the clipboard, falling back to the older select-and-copy way
 * where the clipboard API is blocked. */
export async function copyText(text: string): Promise<boolean> {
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

/** "Open in Simplify" and "Open posting" for an application's saved link. */
export function JobLinks({ links, className = "btn small ghost" }: { links: Links | undefined; className?: string }) {
  if (!links?.simplify && !links?.posting) return null;
  return (
    <>
      {links.simplify && <a className={className} href={links.simplify} target="_blank" rel="noreferrer">Open in Simplify ↗</a>}
      {links.posting && <a className={className} href={links.posting} target="_blank" rel="noreferrer">Open posting ↗</a>}
    </>
  );
}
