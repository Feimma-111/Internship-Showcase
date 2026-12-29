// Motion for the whole app, on the browser's own Web Animations API. Only transform and opacity move, so nothing
// here causes a relayout, and every helper does nothing when the system asks for reduced motion.
// The same timings are in styles.css as --t-fast, --t-base, --t-slow and --ease-out.

import { Component, createRef, useLayoutEffect, useRef, type HTMLAttributes, type RefObject } from "react";

export const TIME = { fast: 100, base: 150, slow: 200 } as const;
export const EASE = {
  out: "cubic-bezier(0.2, 0.8, 0.2, 1)",
  // A critically damped spring: quick start, soft landing, no overshoot.
  spring: "linear(0, 0.13 6%, 0.38 14%, 0.6 23%, 0.77 33%, 0.88 44%, 0.95 57%, 0.985 73%, 1)",
} as const;
export const STAGGER = { step: 25, max: 4, duration: 120 } as const;   // the last item lands at 220ms

export const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export function animate(el: Element, frames: Keyframe[], options: KeyframeAnimationOptions): Animation | null {
  if (reducedMotion()) return null;
  return el.animate(frames, { easing: EASE.out, ...options });
}

const onScreen = (r: DOMRect) => r.bottom > 0 && r.top < window.innerHeight && r.width > 0;

interface FlipProps extends HTMLAttributes<HTMLDivElement> {
  /** Changes whenever items may have moved; other renders cost nothing. */
  signature: string;
  /** Changes when it's a different list altogether, which comes in staggered. */
  view?: string;
}

/** Glides every [data-flip] element inside it from where it was to where it is now. Positions are read just before
 *  React changes the page, so an interrupted move continues from wherever the element happens to be. */
export class Flip extends Component<FlipProps> {
  private box = createRef<HTMLDivElement>();

  private items(): HTMLElement[] {
    return [...(this.box.current?.querySelectorAll<HTMLElement>("[data-flip]") ?? [])];
  }

  private enter(items: HTMLElement[]) {
    items.filter((el) => onScreen(el.getBoundingClientRect())).forEach((el, i) => {
      animate(el, [{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }],
        { duration: STAGGER.duration, delay: Math.min(i, STAGGER.max) * STAGGER.step, fill: "backwards" });
    });
  }

  componentDidMount() {
    this.enter(this.items());
  }

  getSnapshotBeforeUpdate(previous: FlipProps) {
    if (previous.signature === this.props.signature || reducedMotion()) return null;
    return new Map(this.items().map((el) => [el.dataset.flip!, el.getBoundingClientRect()]));
  }

  componentDidUpdate(previous: FlipProps, _state: unknown, before: Map<string, DOMRect> | null) {
    if (!before) return;
    const items = this.items();
    if (previous.view !== this.props.view) {
      this.enter(items);
      return;
    }
    for (const el of items) for (const a of el.getAnimations()) if (a.id === "flip") a.cancel();
    // Read every position first, then animate, so the browser lays the page out once.
    const moves = items.map((el) => ({ el, from: before.get(el.dataset.flip!), to: el.getBoundingClientRect() }));
    for (const { el, from, to } of moves) {
      if (!onScreen(to)) continue;
      if (!from || !onScreen(from)) {
        animate(el, [{ opacity: 0, transform: "scale(0.98)" }, { opacity: 1, transform: "none" }], { duration: TIME.base });
        continue;
      }
      const dx = from.left - to.left;
      const dy = from.top - to.top;
      if (Math.abs(dx) + Math.abs(dy) < 1) continue;
      animate(el, [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }],
        { duration: TIME.slow, easing: EASE.spring, id: "flip" });
    }
  }

  render() {
    const { signature: _signature, view: _view, ...rest } = this.props;
    return <div ref={this.box} {...rest} />;
  }
}

/** Slides a highlight behind the active button or link of a group. Put <SlideMark /> inside the group; the active
 *  one is found by its aria-pressed or aria-current. */
export function useSlideMark<T extends HTMLElement>(): RefObject<T | null> {
  const group = useRef<T>(null);
  const last = useRef<HTMLElement | null>(null);

  const place = (slide: boolean) => {
    const box = group.current;
    const mark = box?.querySelector<HTMLElement>(":scope > .slide-mark");
    if (!box || !mark) return;
    const active = box.querySelector<HTMLElement>(':scope > [aria-pressed="true"], :scope > [aria-current="page"]');
    mark.style.opacity = active ? "1" : "0";
    if (!active) {
      last.current = null;
      return;
    }
    const from = mark.getBoundingClientRect();
    const moved = last.current !== null && last.current !== active;
    last.current = active;
    mark.style.left = `${active.offsetLeft}px`;
    mark.style.top = `${active.offsetTop}px`;
    mark.style.width = `${active.offsetWidth}px`;
    mark.style.height = `${active.offsetHeight}px`;
    if (!slide || !moved) return;
    const to = mark.getBoundingClientRect();
    if (!to.width) return;
    mark.getAnimations().forEach((a) => a.cancel());
    animate(mark, [
      { transform: `translate(${from.left - to.left}px, ${from.top - to.top}px) scale(${from.width / to.width}, ${from.height / to.height})` },
      { transform: "none" },
    ], { duration: TIME.base + 10, easing: EASE.spring });
  };

  useLayoutEffect(() => place(true));
  useLayoutEffect(() => {
    if (!group.current) return;
    const watch = new ResizeObserver(() => place(false));
    watch.observe(group.current);
    for (const item of group.current.querySelectorAll(":scope > :not(.slide-mark)")) watch.observe(item);   // a badge can widen one
    return () => watch.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return group;
}

export const SlideMark = () => <span className="slide-mark" aria-hidden />;

/** Fades an element out after React removes it, so closing never waits for an animation. ``part`` picks a child
 *  that moves while the whole fades. */
export function useLeave(ref: RefObject<HTMLElement | null>, part?: { selector: string; to: () => string }) {
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    return () => {
      const parent = el.parentElement;
      const next = el.nextSibling;
      const scrolled = part ? el.querySelector(part.selector)?.scrollTop ?? 0 : 0;
      queueMicrotask(() => {
        if (!parent || el.isConnected || reducedMotion()) return;
        el.inert = true;
        el.classList.add("leaving");   // stops its entrance from playing again
        el.setAttribute("aria-hidden", "true");
        el.style.pointerEvents = "none";
        parent.insertBefore(el, next?.parentNode === parent ? next : null);
        const inner = part && el.querySelector(part.selector);
        if (inner) {
          inner.scrollTop = scrolled;
          animate(inner, [{ transform: "none" }, { transform: part.to() }], { duration: TIME.base, fill: "forwards", easing: "ease-in" });
        }
        const fade = animate(el, [{ opacity: 1 }, { opacity: 0 }], { duration: TIME.base, fill: "forwards", easing: "ease-in" });
        const done = () => el.remove();
        if (fade) fade.finished.then(done, done);
        else done();
        window.setTimeout(done, 400);   // even if the tab is in the background
      });
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}

const CONFETTI = ["var(--s-offer)", "var(--s-applied)", "var(--s-oa)", "var(--s-interview)", "var(--warn)"];

/** An offer: a small burst of confetti and a warm glow. Only ever used for that. */
export function celebrate(x = window.innerWidth / 2, y = window.innerHeight / 3) {
  if (reducedMotion()) return;
  const layer = document.createElement("div");
  layer.className = "confetti";
  layer.setAttribute("aria-hidden", "true");
  layer.style.left = `${x}px`;
  layer.style.top = `${y}px`;
  document.body.appendChild(layer);

  const glow = document.createElement("i");
  glow.className = "glow";
  layer.appendChild(glow);
  animate(glow, [{ opacity: 0, transform: "scale(0.3)" }, { opacity: 1, offset: 0.25 }, { opacity: 0, transform: "scale(1)" }],
    { duration: 900, fill: "both" });

  for (let i = 0; i < 28; i++) {
    const bit = document.createElement("b");
    bit.style.background = CONFETTI[i % CONFETTI.length];
    layer.appendChild(bit);
    const angle = (i / 28) * Math.PI * 2 + Math.random() * 0.4;
    const reach = 60 + Math.random() * 90;
    const dx = Math.cos(angle) * reach;
    const dy = Math.sin(angle) * reach - 40;
    const spin = Math.random() * 540 - 270;
    animate(bit, [
      { transform: "translate(0, 0) scale(0.4)", opacity: 1 },
      { transform: `translate(${dx}px, ${dy}px) rotate(${spin / 2}deg)`, opacity: 1, offset: 0.45 },
      { transform: `translate(${dx * 1.15}px, ${dy + 110}px) rotate(${spin}deg)`, opacity: 0 },
    ], { duration: 700 + Math.random() * 200, fill: "both", easing: "cubic-bezier(0.15, 0.7, 0.4, 1)" });
  }
  window.setTimeout(() => layer.remove(), 1000);
}
