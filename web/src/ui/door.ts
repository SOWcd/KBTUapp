// The door: a screen opens out of the round control that was tapped and goes back into it (the assistant, the map,
// the Feed, the Gallery, the News). The control's disc leaves its place, flies to the middle of the screen and bursts
// open to the screen's edges, the screen showing under it as it covers; Back folds the screen into that disc, which
// falls home into the control. One disc moved and scaled, plus opacity: the compositor's work alone. The screen under
// it is painted once and nothing is clipped (a clip-path circle repainted the whole screen every frame on a phone).
// The callers skip it under reduced motion (their own plain fade or rise).
/** glyph: the icon the disc carries, when it is not the control's own (a menu's tile opening out of the menu's button) */
export type From = { x: number; y: number; r: number; el?: HTMLElement | null; glyph?: Element | null };

const D = 240; // the disc's own box: drawn once at this size, scaled from the control's size up past the screen's corners
const OPEN = 360, SHUT = 300;
const ACROSS = 'cubic-bezier(.45, 0, .35, 1)', RISE = 'cubic-bezier(.15, .75, .25, 1)', FALL = 'cubic-bezier(.3, .45, .45, 1)', BURST = 'cubic-bezier(.6, 0, .1, 1)';
let live: Animation[] = [], host: HTMLElement | null = null, away: HTMLElement | null = null;

/** whatever is still playing ends here: Back mid-open, a second opening */
function clear() {
  for (const a of live) a.cancel();
  live = [];
  host?.remove(); host = null;
  if (away) away.style.visibility = '';
  away = null;
}
const play = (el: Element, frames: Keyframe[], opts: KeyframeAnimationOptions) => { const a = el.animate(frames, opts); live.push(a); return a; };

/** the control's double: a disc in the screen's own colour with the control's glyph, the control itself out meanwhile */
function disc(panel: HTMLElement, from: From) {
  clear();
  const w = document.createElement('div'), d = document.createElement('i'), s0 = (2 * from.r) / D;
  w.className = 'kb-door';
  const bg = getComputedStyle(panel).backgroundColor;
  if (bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent') d.style.backgroundColor = bg;
  const svg = from.glyph ?? from.el?.querySelector('svg'), g = svg ? svg.cloneNode(true) as SVGElement : null;
  if (svg && g) { g.style.width = g.style.height = `${svg.getBoundingClientRect().width / s0}px`; d.append(g); }
  w.append(d);
  document.body.append(w);
  host = w;
  if (from.el) { away = from.el; away.style.visibility = 'hidden'; }
  const cx = innerWidth / 2, cy = innerHeight / 2;
  return { w, d, g, s0, cx, cy, cover: Math.hypot(innerWidth, innerHeight) / D };
}

/** the screen `panel` (already in its place) opens out of `from`; the returned animation is the panel's own */
export function doorOpen(panel: HTMLElement, from: From): Animation {
  const { w, d, g, s0, cx, cy, cover } = disc(panel, from);
  const fly = { duration: OPEN * 0.42, fill: 'both' } as const, all = { duration: OPEN, fill: 'both' } as const;
  // an arc to the middle: across on one curve, up on another (two properties of one box)
  play(w, [{ translate: `${from.x}px 0` }, { translate: `${cx}px 0` }], { ...fly, easing: ACROSS });
  play(w, [{ transform: `translateY(${from.y}px)` }, { transform: `translateY(${cy}px)` }], { ...fly, easing: RISE });
  // it swells on the way, then bursts past the corners; clear again once the screen stands under it
  play(d, [{ scale: `${s0}`, easing: 'ease-out' }, { scale: `${s0 * 1.4}`, offset: 0.36, easing: BURST }, { scale: `${cover * 1.25}` }], all);
  play(d, [{ opacity: 1 }, { opacity: 1, offset: 0.78 }, { opacity: 0 }], all);
  if (g) play(g, [{ opacity: 1 }, { opacity: 1, offset: 0.3 }, { opacity: 0, offset: 0.6 }, { opacity: 0 }], all);
  const a = play(panel, [{ opacity: 0 }, { opacity: 0, offset: 0.66 }, { opacity: 1, offset: 0.78 }, { opacity: 1 }], { duration: OPEN });
  a.addEventListener('finish', () => { if (host === w) clear(); });
  return a;
}

/** ...and goes back into it: the returned animation holds the panel gone until its owner takes it away */
export function doorShut(panel: HTMLElement, from: From): Animation {
  const { w, d, g, s0, cx, cy, cover } = disc(panel, from);
  const fly = { duration: SHUT * 0.5, delay: SHUT * 0.5, fill: 'both' } as const, all = { duration: SHUT, fill: 'both' } as const;
  play(w, [{ translate: `${cx}px 0` }, { translate: `${from.x}px 0` }], { ...fly, easing: ACROSS });
  play(w, [{ transform: `translateY(${cy}px)` }, { transform: `translateY(${from.y}px)` }], { ...fly, easing: FALL });
  // the disc comes over the screen, the screen goes under it, and it folds to the control's size on its way home
  play(d, [{ scale: `${cover * 1.02}` }, { scale: `${cover * 1.02}`, offset: 0.15, easing: 'cubic-bezier(.5, 0, .2, 1)' }, { scale: `${s0 * 1.4}`, offset: 0.62, easing: 'ease-in-out' }, { scale: `${s0}` }], all);
  play(d, [{ opacity: 0 }, { opacity: 1, offset: 0.15 }, { opacity: 1 }], all);
  if (g) play(g, [{ opacity: 0 }, { opacity: 0, offset: 0.45 }, { opacity: 1, offset: 0.75 }, { opacity: 1 }], all);
  const a = panel.animate([{ opacity: 1 }, { opacity: 1, offset: 0.15 }, { opacity: 0, offset: 0.17 }, { opacity: 0 }], { duration: SHUT, fill: 'forwards' }); // (not in `live`: it holds its end)
  a.addEventListener('finish', () => {
    if (host !== w) return;
    clear();
    // the control takes its disc back
    from.el?.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.12)', offset: 0.3 }, { transform: 'scale(1)' }], { duration: 320, easing: 'ease-out' });
  });
  return a;
}
