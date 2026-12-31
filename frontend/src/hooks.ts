import { useCallback, useEffect, useState } from "react";

export interface AsyncState<T> { data?: T; error?: string; loading: boolean; reload: () => void }

/** Load data when ``deps`` change; ``reload()`` loads it again. */
export function useAsync<T>(load: () => Promise<T>, deps: unknown[]): AsyncState<T> {
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: true });
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let cancelled = false;
    setState((previous) => ({ ...previous, loading: true }));
    load().then(
      (data) => !cancelled && setState({ data, loading: false }),
      (error: Error) => !cancelled && setState((previous) => ({ ...previous, error: error.message, loading: false })),
    );
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, version]);

  return { ...state, reload };
}

export type ThemeChoice = "system" | "light" | "dark";

export function applyTheme(choice: ThemeChoice) {
  const root = document.documentElement;
  if (choice === "system") delete root.dataset.theme;
  else root.dataset.theme = choice;
  // The phone's status bar follows a theme picked in Settings, not just the phone's own.
  for (const meta of document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) {
    const own = meta.media.includes("dark") ? "dark" : "light";
    meta.content = (choice === "system" ? own : choice) === "dark" ? "#0e1014" : "#f5f6f8";
  }
  try {
    localStorage.setItem("theme", choice);
  } catch {
    /* private window: the theme just isn't remembered */
  }
  window.dispatchEvent(new Event("themechange"));
}

export interface ChartTheme {
  forward: string; rejected: string; none: string; grid: string; text2: string; muted: string; surface: string;
}

function readTheme(): ChartTheme {
  const css = getComputedStyle(document.documentElement);
  const v = (name: string) => css.getPropertyValue(name).trim();
  return {
    forward: v("--series-forward"), rejected: v("--series-rejected"), none: v("--series-none"), grid: v("--grid"),
    text2: v("--text-2"), muted: v("--muted"), surface: v("--surface"),
  };
}

/** Chart colors from the CSS tokens, updated when light/dark changes. */
export function useChartTheme(): ChartTheme {
  const [theme, setTheme] = useState(readTheme);
  useEffect(() => {
    const update = () => setTheme(readTheme());
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    media.addEventListener("change", update);
    window.addEventListener("themechange", update);
    return () => {
      media.removeEventListener("change", update);
      window.removeEventListener("themechange", update);
    };
  }, []);
  return theme;
}

/** The page and its options live in the URL hash: #/odds?app=12 */
export interface Route { page: string; params: URLSearchParams }

export function readRoute(): Route {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [page, query] = raw.split("?");
  return { page: page || "showcase", params: new URLSearchParams(query || "") };
}

export function useRoute(): Route {
  const [route, setRoute] = useState(readRoute);
  useEffect(() => {
    const update = () => setRoute(readRoute());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return route;
}

export function go(page: string, params?: Record<string, string | number>) {
  const query = params ? "?" + new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString() : "";
  window.location.hash = `#/${page}${query}`;
}

/** The current time, refreshed every minute while something shows it. */
export function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  return now;
}
