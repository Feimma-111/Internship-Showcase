import { useEffect, useRef, useState } from "react";
import type { PlaceCount } from "../places";
import { SlideMark, useLeave, useSlideMark } from "../motion";
import { usePanel } from "./ui";

const CHIPS = 5;

/** Chips for the most common places, and a searchable list of all of them. */
export function PlaceFilter({ places, value, onChange }: { places: PlaceCount[]; value: string; onChange: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const group = useSlideMark<HTMLDivElement>();
  if (places.length < 2) return null;
  const chips = places.slice(0, CHIPS);
  const chosen = places.find((p) => p.id === value);
  if (chosen && !chips.includes(chosen)) chips[chips.length - 1] = chosen;

  return (
    <div className="places">
      <div className="place-chips" role="group" aria-label="Place" ref={group}>
        <SlideMark />
        <button aria-pressed={!chosen} onClick={() => onChange("")}>Everywhere</button>
        {chips.map((p) => (
          <button key={p.id} aria-pressed={p.id === value} onClick={() => onChange(p.id === value ? "" : p.id)}>
            {p.label} <span className="mono">{p.count}</span>
          </button>
        ))}
      </div>
      {places.length > CHIPS && (
        <div className="popover-anchor">
          <button className="btn ghost small" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen(!open)}>More places</button>
          {open && <PlaceSearch places={places} value={value} onClose={() => setOpen(false)}
            onPick={(id) => { onChange(id); setOpen(false); }} />}
        </div>
      )}
    </div>
  );
}

const KINDS = { country: "Country", state: "State", remote: "" };

function PlaceSearch({ places, value, onPick, onClose }: {
  places: PlaceCount[]; value: string; onPick: (id: string) => void; onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  usePanel(box, onClose);
  useLeave(box);
  useEffect(() => {
    const outside = (e: PointerEvent) => {
      const anchor = box.current?.parentElement;
      if (anchor && !anchor.contains(e.target as Node)) onClose();
    };
    window.addEventListener("pointerdown", outside);
    return () => window.removeEventListener("pointerdown", outside);
  });
  const q = query.trim().toLowerCase();
  const found = places.filter((p) => p.label.toLowerCase().includes(q));
  useEffect(() => { box.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" }); }, [at]);

  return (
    <div className="popover" ref={box} tabIndex={-1}>
      <input className="field" autoFocus placeholder="Country or state" aria-label="Search places" value={query}
        role="combobox" aria-expanded aria-controls="place-list" aria-activedescendant={found[at] && `place-${found[at].id}`}
        onChange={(e) => { setQuery(e.target.value); setAt(0); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setAt(Math.min(at + 1, found.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setAt(Math.max(at - 1, 0)); }
          if (e.key === "Enter" && found[at]) { e.preventDefault(); onPick(found[at].id); }
        }} />
      <ul role="listbox" id="place-list" aria-label="Places">
        {found.map((p, i) => (
          <li key={p.id} id={`place-${p.id}`} role="option" aria-selected={i === at} className={p.id === value ? "on" : undefined}
            onPointerMove={() => i !== at && setAt(i)} onClick={() => onPick(p.id)}>
            <span>{p.label}</span><span className="muted small">{KINDS[p.kind]}</span><span className="mono">{p.count}</span>
          </li>
        ))}
        {!found.length && <li className="muted none">No place matches</li>}
      </ul>
    </div>
  );
}
