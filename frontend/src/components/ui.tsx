import { useEffect, useState, type ReactNode } from "react";
import { STATUS_LABELS, type Links, type Status } from "../api";

const GLYPHS: Record<Status, string> = {
  saved: "☆", applied: "↗", oa: "✎", screen: "☎", interview: "◆", final: "★", offer: "✓", accepted: "✓",
  rejected: "✕", withdrawn: "↩", ghosted: "…",
};

/** A status as an icon plus its name, so color never carries it alone. */
export function StatusChip({ status, label }: { status: Status; label?: string }) {
  return (
    <span className={`status s-${status}`}>
      <span className="glyph" aria-hidden>{GLYPHS[status]}</span>
      {label ?? STATUS_LABELS[status]}
    </span>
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
        {width > 0 && <span style={{ width: `${width}%` }} />}
      </span>
      <span className="fig">{figure}</span>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children}
    </div>
  );
}

/** A panel over the page: from the right by default, or centered as a pop-up. */
export function Sheet({ title, subtitle, onClose, wide, center, children }: {
  title: ReactNode; subtitle?: ReactNode; onClose: () => void; wide?: boolean; center?: boolean; children: ReactNode;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className={`sheet-backdrop${center ? " center" : ""}`} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`sheet${wide ? " wide" : ""}${center ? " popup" : ""}`} role="dialog" aria-modal="true">
        <div className="sheet-head">
          <div>
            <h2>{title}</h2>
            {subtitle && <p className="muted small" style={{ marginTop: 4 }}>{subtitle}</p>}
          </div>
          <button className="btn ghost small" onClick={onClose} aria-label="Close">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

// A one-line message at the bottom of the screen ("Saved", "3 marked ghosted").
let showToast: (message: string) => void = () => {};
export const toast = (message: string) => showToast(message);

export function ToastHost() {
  const [message, setMessage] = useState<string | null>(null);
  useEffect(() => {
    let timer: number | undefined;
    showToast = (m) => {
      setMessage(m);
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setMessage(null), 3200);
    };
    return () => window.clearTimeout(timer);
  }, []);
  return message ? <div className="toast" role="status">{message}</div> : null;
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
