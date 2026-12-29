import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, type Application } from "../api";
import { go } from "../hooks";
import { useLeave } from "../motion";
import { panelOpen, StatusChip, usePanel } from "./ui";

export const PALETTE_KEY = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘K" : "Ctrl K";

interface Command { key: string; group: string; label: string; detail?: string; app?: Application; run: () => void }

/** ⌘K: jump to a page, an application, or a common action. */
export function Palette({ pages }: { pages: { id: string; label: string }[] }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== "k" || !(e.metaKey || e.ctrlKey) || e.shiftKey || e.altKey) return;
      e.preventDefault();
      setOpen((was) => (was ? false : !panelOpen()));   // not on top of another panel
    };
    const show = () => setOpen(true);
    window.addEventListener("keydown", onKey);
    window.addEventListener("openpalette", show);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("openpalette", show);
    };
  }, []);
  return open ? <PaletteBox pages={pages} onClose={() => setOpen(false)} /> : null;
}

function PaletteBox({ pages, onClose }: { pages: { id: string; label: string }[]; onClose: () => void }) {
  const [apps, setApps] = useState<Application[]>([]);
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);
  const backdrop = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  usePanel(box, onClose);
  useLeave(backdrop, { selector: ".palette", to: () => "scale(0.98)" });
  useEffect(() => {
    let gone = false;
    api.applications().then((a) => !gone && setApps(a), () => undefined);
    return () => { gone = true; };
  }, []);

  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const hit = (text: string) => words.every((w) => text.toLowerCase().includes(w));
  const actions: { label: string; to: Record<string, string | number> }[] = [
    { label: "Add an application", to: { add: 1 } }, { label: "Import a CSV", to: { import: 1 } },
    { label: "Show the pipeline", to: { view: "pipeline" } }, { label: "Show the table", to: { view: "table" } },
    { label: "Show the timeline", to: { view: "timeline" } },
  ];
  const commands: Command[] = [
    ...actions.map(({ label, to }, i) => ({ key: `action-${i}`, group: "Actions", label, run: () => go("applications", to) })),
    ...pages.map((p) => ({ key: p.id, group: "Go to", label: p.label, run: () => go(p.id) })),
  ].filter((c) => hit(c.label));
  const found: Command[] = !words.length ? [] : apps.filter((a) => hit(`${a.company} ${a.role} ${a.location}`)).slice(0, 8)
    .map((a) => ({ key: `app-${a.id}`, group: "Applications", label: a.company, detail: a.role, app: a, run: () => go("applications", { open: a.id }) }));
  const list = [...found, ...commands];
  const run = (c: Command | undefined) => {
    if (!c) return;
    onClose();
    c.run();
  };
  useEffect(() => { box.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" }); }, [at]);

  return createPortal(
    <div className="sheet-backdrop palette-backdrop" ref={backdrop} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="palette" ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Search and commands">
        <input autoFocus placeholder="Find an application, page or action" aria-label="Search" value={query}
          role="combobox" aria-expanded aria-controls="palette-list" aria-activedescendant={list[at] && `cmd-${list[at].key}`}
          onChange={(e) => { setQuery(e.target.value); setAt(0); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setAt((at + 1) % Math.max(1, list.length)); }
            if (e.key === "ArrowUp") { e.preventDefault(); setAt((at - 1 + list.length) % Math.max(1, list.length)); }
            if (e.key === "Enter") { e.preventDefault(); run(list[at]); }
          }} />
        <ul role="listbox" id="palette-list" aria-label="Results">
          {list.map((c, i) => (
            <li key={c.key} id={`cmd-${c.key}`} role="option" aria-selected={i === at}
              onPointerMove={() => i !== at && setAt(i)} onClick={() => run(c)}>
              <span className="what"><strong>{c.label}</strong>{c.detail && <span className="muted"> {c.detail}</span>}</span>
              {c.app ? <StatusChip status={c.app.status} /> : <span className="muted small">{c.group}</span>}
            </li>
          ))}
          {!list.length && <li className="muted none">Nothing matches “{query}”</li>}
        </ul>
      </div>
    </div>,
    document.body,
  );
}
