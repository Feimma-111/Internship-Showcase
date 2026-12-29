import { useCallback, useEffect, useRef, useState } from "react";
import { api, type AIStatus } from "./api";
import { Palette, PALETTE_KEY } from "./components/Palette";
import { Icon, toast, ToastHost } from "./components/ui";
import { WhileAway } from "./components/WhileAway";
import { aiPlace } from "./format";
import { applyTheme, go, useAsync, useRoute } from "./hooks";
import { SlideMark, useSlideMark } from "./motion";
import { Applications } from "./pages/Applications";
import { Chat } from "./pages/Chat";
import { Ghosted } from "./pages/Ghosted";
import { Odds } from "./pages/Odds";
import { Resume } from "./pages/Resume";
import { Settings } from "./pages/Settings";
import { Showcase } from "./pages/Showcase";
import { FRESH, isNarrowed, loadSession, saveSession } from "./session";

const PAGES = [
  { id: "showcase", label: "Showcase" },
  { id: "applications", label: "Applications" },
  { id: "ghosted", label: "Ghosted" },
  { id: "odds", label: "Odds check" },
  { id: "chat", label: "Ask AI" },
  { id: "resume", label: "Resume" },
  { id: "settings", label: "Settings" },
];

/** Shared by every page: whether the local AI is reachable, and a way to say
 *  "data changed" so the nav's ghost count and other pages refresh. */
export interface PageProps {
  ai: AIStatus | undefined;
  version: number;
  changed: () => void;
  refreshAI: () => void;
}

/** Opening the app with no page in the address goes back to the page you were last on. Runs before anything draws. */
const last = loadSession();
const reopened = !window.location.hash && last.page !== FRESH.page && PAGES.some((p) => p.id === last.page);
if (reopened) window.history.replaceState(null, "", `#/${last.page}`);

/** Says so when something from last time came back, with a way out if it's hiding applications. */
function announceRestore() {
  const onApplications = /^#\/applications\b/.test(window.location.hash);
  const setUp = onApplications && (isNarrowed(last) || last.view !== FRESH.view);
  if (!reopened && !setUp) return;
  toast("Restored from last session", {
    icon: "restore",
    action: onApplications && isNarrowed(last)
      ? { label: "Clear filters", run: () => window.dispatchEvent(new Event("clearfilters")) } : undefined,
  });
}

export default function App() {
  const route = useRoute();
  const nav = useSlideMark<HTMLElement>();
  const [version, setVersion] = useState(0);
  const changed = useCallback(() => setVersion((v) => v + 1), []);
  const [aiVersion, setAiVersion] = useState(0);
  const ai = useAsync(() => api.aiStatus(aiVersion > 0), [aiVersion]);
  const refreshAI = useCallback(() => setAiVersion((v) => v + 1), []);
  const ghosts = useAsync(api.ghosts, [version]);
  const settings = useAsync(api.settings, []);

  useEffect(() => {
    if (settings.data) applyTheme(settings.data.theme);
  }, [settings.data]);

  // Check the AI again every couple of minutes, so a machine that's switched back on shows up.
  useEffect(() => {
    const timer = window.setInterval(refreshAI, 120_000);
    return () => window.clearInterval(timer);
  }, [refreshAI]);

  const flagged = ghosts.data ? ghosts.data.ghosted.length + ghosts.data.stalled.length : 0;
  const page = PAGES.some((p) => p.id === route.page) ? route.page : "showcase";
  useEffect(() => saveSession({ page }), [page]);
  const announced = useRef(false);
  useEffect(() => {
    if (announced.current) return;
    announced.current = true;
    announceRestore();
  }, []);
  const props: PageProps = { ai: ai.data, version, changed, refreshAI };

  if (settings.error && !settings.data) {
    return (
      <main>
        <div className="card stack">
          <h1>Can't reach the server</h1>
          <p>{settings.error}</p>
          <p className="hint">Start it with <strong>Internship Showcase.command</strong>, then reload this page.</p>
        </div>
      </main>
    );
  }

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <a className="brand" href="#/showcase" style={{ color: "inherit", textDecoration: "none" }}>
            <span className="brand-mark" aria-hidden>
              <svg width="16" height="16" viewBox="0 0 32 32"><path d="M5 23l7-7 4 4 9-10" fill="none" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" /><path d="M19 10h6v6" fill="none" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </span>
            Internship Showcase
          </a>
          <nav className="nav" aria-label="Pages" ref={nav}>
            <SlideMark />
            {PAGES.map((p) => (
              <a key={p.id} href={`#/${p.id}`} aria-current={page === p.id ? "page" : undefined}>
                {p.label}
                {p.id === "ghosted" && flagged > 0 && <span className="count mono">{flagged}</span>}
              </a>
            ))}
          </nav>
          <button className="find" onClick={() => window.dispatchEvent(new Event("openpalette"))} aria-label="Search and commands" title="Search and commands">
            <Icon name="search" size={15} /><kbd>{PALETTE_KEY}</kbd>
          </button>
          <AIPill status={ai.data} loading={ai.loading} />
        </div>
      </header>
      <main key={page}>
        {page === "showcase" && <Showcase {...props} />}
        {page === "applications" && <Applications {...props} params={route.params} />}
        {page === "ghosted" && <Ghosted {...props} />}
        {page === "odds" && <Odds {...props} params={route.params} />}
        {page === "chat" && <Chat {...props} />}
        {page === "resume" && <Resume {...props} />}
        {page === "settings" && <Settings {...props} />}
      </main>
      <WhileAway onChanged={changed} />
      <Palette pages={PAGES} />
      <ToastHost />
    </>
  );
}

function AIPill({ status, loading }: { status: AIStatus | undefined; loading: boolean }) {
  let text = "Checking AI…";
  let dot = "";
  let title = "";
  if (status?.on) {
    // Kept short so the menu has room: the tooltip says the rest.
    const where = status.fallback ? "fallback" : aiPlace(status.url, { short: true });
    text = `${status.model?.replace(/:latest$/, "")} · ${where}`;
    dot = status.fallback ? "fallback" : "on";
    title = status.fallback
      ? `${aiPlace(status.configured_url)} isn't answering, so Ollama on this computer is being used`
      : `Local AI at ${status.url}`;
  } else if (status && !loading) {
    text = "AI off";
    title = status.reason ?? "";
  }
  return (
    <button className="ai-pill" title={title} onClick={() => go("settings")}>
      <span className={`dot ${dot}`} />
      <span className="ai-pill-text">{text}</span>
    </button>
  );
}
