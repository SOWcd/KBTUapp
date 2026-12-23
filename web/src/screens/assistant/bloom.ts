// Liquid-glass bloom: a monochrome glass orb lifts from the assistant's button on an arc, swells
// with a specular sweep and dissolves as the screen materializes; Back re-forms the orb and it
// falls home. Transform and opacity only. The caller (orb.ts) skips this under reduced motion.
//
// The glass orb: a 200 px circle with radial-gradient highlights (a specular spot at upper-left,
// a depth shadow at lower-right, a bright edge ring) painted once and moved by scale alone. A
// highlight band inside the orb (clipped by overflow) translates across during flight — the glass
// catching light as it moves through space.

import type { Iris } from '../../lib/state/sheets';
import { motion } from '../../ui/motion';

const O = 200, H = O / 2;

// --- styles injected once into <head> ---
let ready = false;
function ensure() {
  if (ready) return;
  ready = true;
  const s = document.createElement('style');
  s.textContent =
    `.kb-bloom{position:fixed;left:0;top:0;z-index:var(--z-ask);pointer-events:none;will-change:transform}` +
    `.kb-bloom>i{position:absolute;left:${-H}px;top:${-H}px;width:${O}px;height:${O}px;border-radius:50%;overflow:hidden;` +
    `background:radial-gradient(circle at 32% 26%,rgba(255,255,255,.18),rgba(255,255,255,.04) 35%,transparent 55%),` +
    `radial-gradient(circle at 68% 74%,rgba(0,0,0,.07),transparent 55%),var(--bg);` +
    `box-shadow:inset 0 1px 2px rgba(255,255,255,.14),inset 0 -1px 2px rgba(0,0,0,.04),inset 0 0 0 1px rgba(128,128,128,.12);` +
    `will-change:transform,opacity}` +
    `.kb-bloom>i>b{position:absolute;left:${-O * .8 | 0}px;top:${-O * .8 | 0}px;width:${O * 2.6 | 0}px;height:${O * 2.6 | 0}px;` +
    `background:linear-gradient(135deg,transparent 44%,rgba(255,255,255,.15) 48%,rgba(255,255,255,.24) 50%,rgba(255,255,255,.15) 52%,transparent 56%);` +
    `will-change:transform,opacity}`;
  document.head.append(s);
}

// --- easing curves ---
const ARC = 'cubic-bezier(.42,0,.36,1)';    // gentle horizontal arc
const UP = 'cubic-bezier(.12,.82,.22,1)';    // spring decel rising
const DN = 'cubic-bezier(.32,.48,.48,1)';    // gentle accel falling
const BURST = 'cubic-bezier(.48,0,.06,1)';   // explosive swell after the float

// --- state: one set of overlays at a time, cleared on a new open/close or on finish ---
let live: Animation[] = [], host: HTMLElement | null = null, away: SVGElement | null = null;

function clear() {
  host?.remove(); host = null;                     // DOM first: no flash from cancelled fills
  for (const x of live) x.cancel(); live = [];
  if (away) { away.style.visibility = ''; away = null; }
}
const p = (el: Element, f: Keyframe[], o: KeyframeAnimationOptions) => { const x = el.animate(f, o); live.push(x); return x; };

/** Build the glass orb overlay, hide the button's icon, return the three layers */
function glass(i: Iris) {
  ensure(); clear();
  const w = document.createElement('div'); w.className = 'kb-bloom';
  const d = document.createElement('i'), b = document.createElement('b');
  d.append(b); w.append(d); document.body.append(w); host = w;
  const svg = i.el?.querySelector('svg');
  if (svg) { away = svg as SVGElement; svg.style.visibility = 'hidden'; }
  return { w, d, b };
}

/** The screen `el` (already in its place) opens from `i`; `to` is the particle sphere, if visible */
export function bloomOpen(el: HTMLElement, i: Iris, to: HTMLElement | null): Animation {
  const { w, d, b } = glass(i);
  const m = motion(), t = to?.getBoundingClientRect();
  const cx = t ? t.left + t.width / 2 : innerWidth / 2;
  const cy = t ? t.top + t.height / 2 : innerHeight * .33;
  const s0 = (2 * i.r) / O, s1 = t ? Math.max(t.width, t.height) / O : 1.2;
  const FLY = 380, arc = { duration: FLY * .55, fill: 'both' as const };

  // arc to target: horizontal and vertical on separate curves (the app's motion language)
  p(w, [{ translate: `${i.x}px 0` }, { translate: `${cx}px 0` }], { ...arc, easing: ARC });
  p(w, [{ transform: `translateY(${i.y}px)` }, { transform: `translateY(${cy}px)` }], { ...arc, easing: UP });
  // swell as it rises, overshoot at the target, settle
  p(d, [{ scale: `${s0}`, easing: 'ease-out' }, { scale: `${s0 * 2.4}`, offset: .35, easing: BURST },
    { scale: `${s1 * 1.1}`, offset: .72 }, { scale: `${s1}` }], { duration: FLY, fill: 'both' });
  // dissolve as the screen stands behind it
  p(d, [{ opacity: 1 }, { opacity: 1, offset: .6 }, { opacity: 0 }], { duration: FLY, fill: 'both' });
  // specular sweep across the glass surface
  p(b, [{ transform: 'translate(-140%,-140%)', opacity: 0 }, { opacity: 1, offset: .12 },
    { transform: 'translate(20%,20%)', opacity: .4, offset: .6 }, { transform: 'translate(80%,80%)', opacity: 0 }],
    { duration: FLY, fill: 'both' });

  // the sphere springs in where the orb settled
  if (to) {
    const spring = p(to, [{ opacity: 0, transform: 'scale(.2)' }, { opacity: 1, transform: 'scale(1)' }],
      { duration: m.spring + 60, delay: FLY * .45, easing: m.easeBounce, fill: 'backwards' });
    spring.addEventListener('finish', () => { if (host === w) clear(); });
  }

  // the screen materializes; not in `live` — Sheet owns its lifecycle
  const up = el.animate([{ opacity: 0 }, { opacity: 1 }],
    { duration: 180, delay: FLY * .35, easing: 'ease-out', fill: 'backwards' });
  if (!to) up.addEventListener('finish', () => { if (host === w) clear(); });
  return up;
}

/** ...and closes back into the button: the orb re-forms and falls home */
export function bloomShut(el: HTMLElement, i: Iris, to: HTMLElement | null): Animation {
  const { w, d, b } = glass(i);
  const m = motion(), t = to?.getBoundingClientRect();
  const cx = t ? t.left + t.width / 2 : innerWidth / 2;
  const cy = t ? t.top + t.height / 2 : innerHeight * .33;
  const s0 = (2 * i.r) / O, s1 = t ? Math.max(t.width, t.height) / O : 1.2;
  const CLOSE = 380, arc = { duration: CLOSE * .55, delay: CLOSE * .45, fill: 'both' as const };

  // sphere collapses
  if (to) p(to, [{ transform: 'scale(1)', opacity: 1 }, { transform: 'scale(.15)', opacity: 0 }],
    { duration: 180, easing: m.easeIn, fill: 'forwards' });
  // orb re-forms at the sphere's place and contracts as it falls
  p(d, [{ scale: `${s1}`, opacity: 0 }, { scale: `${s1}`, opacity: 1, offset: .15 },
    { scale: `${s0 * 1.5}`, offset: .6, easing: 'ease-in-out' }, { scale: `${s0}` }],
    { duration: CLOSE, fill: 'both' });
  // arc back to button
  p(w, [{ translate: `${cx}px 0` }, { translate: `${i.x}px 0` }], { ...arc, easing: ARC });
  p(w, [{ transform: `translateY(${cy}px)` }, { transform: `translateY(${i.y}px)` }], { ...arc, easing: DN });
  // sweep in reverse
  p(b, [{ transform: 'translate(80%,80%)', opacity: 0 }, { opacity: .6, offset: .4 },
    { transform: 'translate(-100%,-100%)', opacity: 0 }], { duration: CLOSE, fill: 'both' });

  // the screen dissolves quickly as the glass takes over; not in `live`
  const out = el.animate([{ opacity: 1 }, { opacity: 0, offset: .45 }, { opacity: 0 }],
    { duration: CLOSE, fill: 'forwards' });
  out.addEventListener('finish', () => {
    if (host !== w) return;
    clear();
    // the button catches the orb with a bounce
    i.el?.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.12)', offset: .3 }, { transform: 'scale(1)' }],
      { duration: 320, easing: 'ease-out' });
  });
  return out;
}
