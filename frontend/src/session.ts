// Where you left off, kept in this browser: the page you were on and how the Applications page was set up.

export const VIEWS = ["pipeline", "table", "timeline"] as const;
export const FILTERS = ["all", "active", "wins", "closed", "saved"] as const;
export type View = (typeof VIEWS)[number];
export type Filter = (typeof FILTERS)[number];

export interface Session {
  page: string; view: View; filter: Filter; place: string; query: string; compact: boolean;
}
export const FRESH: Session = { page: "showcase", view: "pipeline", filter: "all", place: "", query: "", compact: false };

const KEY = "session";
type Storage = Pick<globalThis.Storage, "getItem" | "setItem">;

/** Read a saved session, ignoring anything missing or no longer valid. */
export function parseSession(raw: string | null): Session {
  let saved: Partial<Record<keyof Session, unknown>> = {};
  try {
    const value = JSON.parse(raw ?? "{}");
    if (value && typeof value === "object") saved = value;
  } catch {
    /* unreadable: start fresh */
  }
  const text = (v: unknown, fallback: string) => (typeof v === "string" ? v.slice(0, 200) : fallback);
  return {
    page: text(saved.page, FRESH.page),
    view: VIEWS.includes(saved.view as View) ? (saved.view as View) : FRESH.view,
    filter: FILTERS.includes(saved.filter as Filter) ? (saved.filter as Filter) : FRESH.filter,
    place: text(saved.place, FRESH.place),
    query: text(saved.query, FRESH.query),
    compact: saved.compact === true,
  };
}

export function loadSession(storage: Storage = localStorage): Session {
  try {
    return parseSession(storage.getItem(KEY));
  } catch {
    return { ...FRESH };   // storage is blocked (a private window)
  }
}

export function saveSession(changes: Partial<Session>, storage: Storage = localStorage): void {
  try {
    storage.setItem(KEY, JSON.stringify({ ...loadSession(storage), ...changes }));
  } catch {
    /* it just isn't remembered */
  }
}

/** Whether a session narrows what's listed, so it's worth saying it came back. */
export const isNarrowed = (s: Session) => s.filter !== FRESH.filter || !!s.place || !!s.query.trim();
