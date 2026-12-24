// Version B of the assistant's opening and Back, behind ?open=b (?startapp=openb in Telegram).
// Same idea as the owner's pick (drop.ts), taken further:
// 1. A leading aura: a soft halo that races 50 ms ahead of the solid drop, preparing the eye
// 2. The hero (particle sculpture) enters on a slow, weighted spring with a trace of rotation — it
//    arrives with authority, not velocity
// 3. Content enters in three beats: hero, greeting, everything else — a readable rhythm instead of
//    a uniform wave front
// 4. Closing gathers content in reverse (nearest parts resist longest), two offset rings on landing
// Transform and opacity only. Reduced motion stays drop.ts's 120 ms fade.
import { kri, type Iris } from '../lib/state/sheets';
import { haptic, tg } from '../lib/tg';
import { motion } from './motion';

const OPEN = 400, OUT = 'cubic-bezier(.22, 1, .36, 1)';
const SHUT = 340, IN = 'cubic-bezier(.42, 0, .15, 1)';
const AURA = 460; // the leading light
const BOX = 240, CORE = 192;
const TURN = 42;

type Point = Pick<Iris, 'x' | 'y' | 'r'>;
type Run = { panel: HTMLElement; els: HTMLElement[]; live: Animation[]; main?: Animation; closing: boolean };
const runs = new WeakMap<HTMLElement, Run>();

let styled = false;
function style() {
  if (styled) return;
  styled = true;
  const s = document.createElement('style');
  // The core: the same solid disc with a lit rim and a rotating glare on it.
  // The aura: a larger, softer ring that arrives just ahead — the light before the matter.
  // Two landing rings: a sharp one (1.5 px) and a softer one (1 px, delayed).
  s.textContent = `
.krb-core, .krb-core > i, .krb-aura, .krb-ring { position: absolute; border-radius: 50%; pointer-events: none; will-change: transform, opacity; }
.krb-core { z-index: var(--z-sheet); width: ${2 * BOX}px; height: ${2 * BOX}px; margin: ${-BOX}px 0 0 ${-BOX}px;
  --rim: rgb(255 255 255 / .65); --glow: rgb(255 255 255 / .16);
  background: radial-gradient(closest-side, var(--bg) 79.6%, var(--rim) 80.3%, var(--glow) 82.4%, transparent 100%); }
html[data-theme='light'] .krb-core { --rim: rgb(255 255 255 / .95); --glow: rgb(0 0 0 / .12); }
.krb-core > i { inset: 0;
  background: radial-gradient(closest-side, transparent 79.2%, rgb(255 255 255 / .94) 80.3%, transparent 85%);
  -webkit-mask: conic-gradient(transparent 20%, #000 50%, transparent 80%);
  mask: conic-gradient(transparent 20%, #000 50%, transparent 80%); }
.krb-aura { z-index: var(--z-sheet); width: ${2 * BOX}px; height: ${2 * BOX}px; margin: ${-BOX}px 0 0 ${-BOX}px;
  background: radial-gradient(closest-side, transparent 68%, var(--rim-a) 78%, transparent 94%);
  --rim-a: rgb(255 255 255 / .10); }
html[data-theme='light'] .krb-aura { --rim-a: rgb(0 0 0 / .05); }
.krb-ring { position: fixed; z-index: var(--z-nav); }`;
  document.head.append(s);
}

const anim = (run: Run, el: Element, frames: PropertyIndexedKeyframes, opts: KeyframeAnimationOptions) => {
  const a = el.animate(frames, { fill: 'both', ...opts });
  run.live.push(a);
  return a;
};

/** where the button is now: its bar may still be sliding back in */
function home(i: Iris): Point {
  const box = i.el?.isConnected ? i.el.getBoundingClientRect() : null;
  if (!box?.width || !box.height) return i;
  const shift = getComputedStyle(i.el!.parentElement!).transform;
  const off = shift === 'none' ? null : new DOMMatrixReadOnly(shift);
  return { x: box.left + box.width / 2 - (off?.e ?? 0), y: box.top + box.height / 2 - (off?.f ?? 0), r: Math.min(box.width, box.height) / 2 };
}

/** Build the drop under the panel, classify its content pieces by role */
function stage(panel: HTMLElement, at: Point, parts: string, closing: boolean) {
  const host = panel.parentElement!, h = host.getBoundingClientRect(), b = panel.getBoundingClientRect();
  const far = Math.hypot(Math.max(at.x - b.left, b.right - at.x), Math.max(at.y - b.top, b.bottom - at.y)) + 8;
  const mid = Math.atan2(b.top + b.height / 2 - at.y, b.left + b.width / 2 - at.x) * 180 / Math.PI - 90;
  const scrim = panel.previousElementSibling, under = scrim?.previousElementSibling;
  const ground = under?.matches('.ground') ? under : null;
  const span = Math.max(1, far - at.r);

  const pieces = [...panel.querySelectorAll<HTMLElement>(parts)].map((el) => {
    const r = el.getBoundingClientRect(), dx = at.x - (r.left + r.width / 2), dy = at.y - (r.top + r.height / 2), d = Math.hypot(dx, dy) || 1;
    const edge = Math.hypot(Math.max(at.x - r.left, r.right - at.x), Math.max(at.y - r.top, r.bottom - at.y));
    const away = Math.min(1, Math.max(0, (edge - at.r) / span));
    const reached = Math.min(OPEN * 0.4, OPEN * (1 - Math.cbrt(1 - away)));
    const hero = el.matches('[data-iris-to]');
    const foot = el.matches(':scope > .foot, .foot');
    const greet = el.matches('.greeting');
    return { el, reached, away, hero, foot, greet, dx, dy, d,
      toward: (px: number, s: number) => `translate3d(${(dx / d) * px}px, ${(dy / d) * px}px, 0) scale(${s})` };
  });

  style();
  const core = document.createElement('i'), glare = document.createElement('i'), aura = document.createElement('i');
  core.className = 'krb-core'; core.setAttribute('aria-hidden', 'true');
  aura.className = 'krb-aura'; aura.setAttribute('aria-hidden', 'true');
  for (const d of [core, aura]) { d.style.left = `${at.x - h.left}px`; d.style.top = `${at.y - h.top}px`; }
  core.append(glare);
  panel.before(aura, core);
  panel.style.background = 'transparent';
  const run: Run = { panel, els: [core, aura], live: [], closing };
  runs.set(panel, run);
  if (ground) anim(run, ground, { opacity: [0, 0] }, { duration: OPEN });
  const s0 = at.r / CORE, cover = far / CORE;
  return { run, core, glare, aura, pieces, mid, s0, cover };
}

function settle(run: Run) {
  for (const a of run.live) a.cancel();
  for (const el of run.els) el.remove();
  run.panel.style.removeProperty('background');
  if (runs.get(run.panel) === run) runs.delete(run.panel);
}

function land(i: Iris, at: Point) {
  haptic.tap();
  // Two rings: a sharp inner one and a softer, slower outer one — the double ripple of a water drop
  for (const [toScale, startOp, ms, delay, w] of [[1.8, 0.5, 380, 0, 1.5], [2.6, 0.2, 580, 70, 1]] as const) {
    const ring = document.createElement('i');
    ring.className = 'krb-ring'; ring.setAttribute('aria-hidden', 'true');
    ring.style.cssText = `left:${at.x - at.r}px;top:${at.y - at.r}px;width:${2 * at.r}px;height:${2 * at.r}px;box-shadow:inset 0 0 0 ${w}px var(--text)`;
    document.body.append(ring);
    const gone = () => ring.remove();
    ring.animate({ transform: ['scale(1)', `scale(${toScale})`], opacity: [startOp, 0] },
      { duration: ms, delay, easing: OUT, fill: 'both' }).finished.then(gone, gone);
  }
  // The button catches it: a four-step spring (squeeze → overshoot → settle → rest)
  if (i.el?.isConnected) {
    i.el.animate([
      { transform: 'scale(1)', offset: 0 },
      { transform: 'scale(.85)', offset: 0.22 },
      { transform: 'scale(1.07)', offset: 0.52 },
      { transform: 'scale(.98)', offset: 0.78 },
      { transform: 'scale(1)', offset: 1 },
    ], { duration: 500, easing: 'ease-out' });
  }
}

function caught(run: Run, a: Animation, i: Iris, at: Point) {
  a.addEventListener('finish', () => {
    for (const el of run.els) el.remove();
    if (runs.get(run.panel) === run) runs.delete(run.panel);
    land(i, at);
  });
  return a;
}

// ---- Opening ----

export function rise(panel: HTMLElement, i: Iris, parts = ':scope > .body, :scope > .foot'): Animation {
  const was = runs.get(panel);
  if (was) settle(was);
  const { run, core, glare, aura, pieces, mid, s0, cover } = stage(panel, i, parts, false);
  const m = motion();

  // The solid drop
  run.main = anim(run, core, { transform: [`scale(${s0})`, `scale(${cover})`] }, { duration: OPEN, easing: OUT });

  // The aura: 12 % larger, races 50 ms ahead, dissolves before the edges
  anim(run, aura, { transform: [`scale(${s0})`, `scale(${cover * 1.14})`] }, { duration: AURA, easing: OUT });
  anim(run, aura, { opacity: [0, 0.85, 0], offset: [0, 0.28, 1] }, { duration: AURA });

  // The glare: sweeps wider (±TURN deg), peaks brightness at 35 % (mid-screen)
  anim(run, glare, { transform: [`rotate(${mid - TURN}deg)`, `rotate(${mid + TURN}deg)`] }, { duration: OPEN, easing: OUT });
  anim(run, glare, { opacity: [0.55, 1, 0.4], offset: [0, 0.35, 1] }, { duration: OPEN });

  // Content in three beats
  for (const p of pieces) {
    if (p.hero) {
      // Beat 1: the sculpture arrives with weight — a slow spring, slight rotation, brief overshoot
      const delay = p.reached;
      anim(run, p.el, { opacity: [0, 1] }, { duration: 200, delay, easing: 'ease-out' });
      anim(run, p.el, {
        transform: ['scale(.4) rotate(5deg)', 'scale(1.06) rotate(-0.5deg)', 'scale(1) rotate(0)'],
        offset: [0, 0.62, 1],
      }, { duration: 500, delay, easing: m.easeBounce });
    } else if (p.greet) {
      // Beat 2: greeting slides in from the button's side, 40 ms after the hero
      const delay = p.reached + 40;
      anim(run, p.el, { opacity: [0, 1] }, { duration: 220, delay, easing: 'ease-out' });
      anim(run, p.el, { transform: [p.toward(22, 0.94), 'none'] }, { duration: 360, delay, easing: m.easeSpring });
    } else if (p.foot) {
      // Beat 3: footer rises cleanly from below
      const delay = Math.max(p.reached, OPEN * 0.3);
      anim(run, p.el, { opacity: [0, 1] }, { duration: 200, delay, easing: 'ease-out' });
      anim(run, p.el, { transform: ['translate3d(0, 28px, 0)', 'none'] }, { duration: 340, delay, easing: m.easeSpring });
    } else {
      // Beat 3: other content (suggestions, gem) — a beat after the greeting, with a subtle bounce
      const delay = p.reached + 70;
      anim(run, p.el, { opacity: [0, 1] }, { duration: 180, delay, easing: 'ease-out' });
      anim(run, p.el, { transform: [p.toward(14, 0.96), 'none'] }, { duration: 300, delay, easing: m.easeBounce });
    }
  }

  void Promise.all(run.live.map((a) => a.finished)).then(() => { if (!run.closing) settle(run); }, () => {});
  const clock = new Animation(new KeyframeEffect(null, null, { duration: OPEN }));
  clock.play();
  return clock;
}

// ---- Closing ----

export function fall(panel: HTMLElement, i: Iris, parts = ':scope > .body, :scope > .foot'): Animation {
  // Mid-opening: reverse every running animation (the same picture the other way)
  const was = runs.get(panel);
  if (was?.main?.playState === 'running' && !was.closing) {
    was.closing = true;
    for (const a of was.live) a.reverse();
    return caught(was, was.main, i, i);
  }
  if (was) settle(was);
  const at = home(i);
  const { run, core, glare, aura, pieces, mid, s0, cover } = stage(panel, at, parts, true);
  // No aura on close
  aura.remove(); run.els = run.els.filter((el) => el !== aura);

  // The drop gathers back into the button
  const a = anim(run, core, { transform: [`scale(${cover})`, `scale(${s0})`] }, { duration: SHUT, easing: IN });
  // The button shows through as the drop arrives
  anim(run, core, { opacity: [1, 0] }, { duration: SHUT * 0.2, delay: SHUT * 0.8, easing: 'ease-in' });
  // The glare reverses, brightening as it concentrates into a smaller circle
  anim(run, glare, { transform: [`rotate(${mid + TURN}deg)`, `rotate(${mid - TURN}deg)`] }, { duration: SHUT, easing: IN });
  anim(run, glare, { opacity: [0.4, 0.75, 1], offset: [0, 0.5, 1] }, { duration: SHUT });

  // Content exits: furthest first, the hero last — each piece drifts toward the button and fades
  const ease = motion().easeIn;
  for (const p of pieces) {
    if (p.hero) {
      // The hero is the last to leave: it contracts with a rotation, as if drawn in
      anim(run, p.el, { opacity: [1, 0], transform: ['scale(1) rotate(0)', 'scale(.55) rotate(-4deg)'] },
        { duration: 180, delay: 70, easing: ease });
    } else {
      // Others are drawn toward the button, furthest first
      const exitDelay = 35 * (1 - p.away);
      anim(run, p.el, { opacity: [1, 0], transform: ['none', p.toward(22, 0.93)] },
        { duration: 120, delay: exitDelay, easing: ease });
    }
  }

  return caught(run, a, i, at);
}

// ---- The gate: ?open=b, kept for the session ----

const kriParts = (el: HTMLElement) => (el.querySelector('[data-iris-to]') ? '[data-iris-to], .greeting, .suggestions, .gem, :scope > .foot' : undefined);

function asked() {
  try {
    if (new URLSearchParams(location.search).get('open') === 'b' || tg.startParam === 'openb') sessionStorage.setItem('kbtu.open', 'b');
    return sessionStorage.getItem('kbtu.open') === 'b';
  } catch { return false; }
}

if (asked()) {
  kri.open = (el, i) => rise(el, i, kriParts(el));
  kri.shut = (el, i) => fall(el, i, kriParts(el));
  kri.calm = (panel, done) => {
    const was = runs.get(panel);
    if (was) settle(was);
    const scrim = panel.previousElementSibling, under = scrim?.previousElementSibling;
    const out = [panel, scrim, under?.matches('.ground') ? under : null].map((el) => el?.animate({ opacity: [1, 0] }, { duration: 120, easing: 'ease-in', fill: 'forwards' }));
    out[0]!.onfinish = done;
  };
}
