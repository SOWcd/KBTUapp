// A screen opening over the tabs out of the round button that was tapped, and its Back: the look `?open=3` (in
// Telegram the start link `startapp=open3`), kept for this session; without it nothing here runs.
// A drop of the screen's own ground leaves the button and spreads over the page as a wave of light: one small disc
// painted once and only scaled, its rim a soft lit line with a glare that slides along it. The screen's parts come up
// as the wave reaches them, each from the button's side, its main object on a spring. Back: the parts go, the drop
// gathers into the button, the button catches it and one ripple leaves its rim.
// Transform and opacity alone while it moves: the screen under the drop is painted once, nothing is clipped, laid out
// or blurred per frame. Back during the opening runs the frame on screen backwards. Reduced motion: a 120 ms fade.
// Any Sheet opened with an iris can use rise() / fall(); the assistant's wiring is at the bottom.
// shortcut: a link switch beside two other looks; once the owner picks, the losers and this switch go.
import { kri, type Iris } from '../lib/state/sheets';
import { haptic, tg } from '../lib/tg';
import { motion } from './motion';

const KEY = 'kbtu.open';
const on = (() => {
  try {
    const asked = new URLSearchParams(location.search).get('open') ?? /^open(\d)$/.exec(tg.startParam)?.[1];
    if (asked) sessionStorage.setItem(KEY, asked);
    return sessionStorage.getItem(KEY) === '3';
  } catch { return false; }
})();

// the wave: out on 1 - (1 - t)^3 exactly (this curve is that polynomial), so the moment it reaches a point is known
const OPEN = 380, OUT = 'cubic-bezier(.3333, 1, .6667, 1)';
// eases out into the button: an ease-in close is fastest at its last frame and hits it
const SHUT = 320, IN = 'cubic-bezier(.45, 0, .2, 1)';
const BOX = 240, CORE = 192; // the disc as painted: its box's half, and how much of that is the solid ground (the rest: the rim and its light)
const TURN = 35;             // the glare slides this far (deg) either side of the way to the screen's middle
const STILL = '(prefers-reduced-motion: reduce)';

type Point = Pick<Iris, 'x' | 'y' | 'r'>;
type Run = { panel: HTMLElement; drop: HTMLElement; live: Animation[]; main?: Animation; closing: boolean };
const runs = new WeakMap<HTMLElement, Run>();

let styled = false;
function style() {
  if (styled) return;
  styled = true;
  const s = document.createElement('style');
  s.textContent = `
.o3-drop, .o3-drop > i, .o3-ring { position: absolute; border-radius: 50%; pointer-events: none; will-change: transform, opacity; }
.o3-drop { z-index: var(--z-sheet); width: ${2 * BOX}px; height: ${2 * BOX}px; margin: ${-BOX}px 0 0 ${-BOX}px; --o3-rim: rgb(255 255 255 / .6); --o3-light: rgb(255 255 255 / .14);
  background: radial-gradient(closest-side, var(--bg) 79.6%, var(--o3-rim) 80.3%, var(--o3-light) 82%, transparent 100%); }
html[data-theme='light'] .o3-drop { --o3-rim: rgb(255 255 255 / .95); --o3-light: rgb(0 0 0 / .13); }
.o3-drop > i { inset: 0; background: radial-gradient(closest-side, transparent 79.4%, rgb(255 255 255 / .9) 80.4%, transparent 84%);
  -webkit-mask: conic-gradient(transparent 28%, #000 50%, transparent 72%); mask: conic-gradient(transparent 28%, #000 50%, transparent 72%); }
.o3-ring { position: fixed; z-index: var(--z-nav); box-shadow: inset 0 0 0 1.5px var(--text); }`;
  document.head.append(s);
}

const play = (run: Run, el: Element, frames: PropertyIndexedKeyframes, opts: KeyframeAnimationOptions) => {
  const a = el.animate(frames, { fill: 'both', ...opts });
  run.live.push(a);
  return a;
};

/** where the button is now (its bar may be sliding back in); gone from the page: where it was */
function home(i: Iris): Point {
  const box = i.el?.isConnected ? i.el.getBoundingClientRect() : null;
  if (!box?.width || !box.height) return i;
  const shift = getComputedStyle(i.el!.parentElement!).transform;
  const off = shift === 'none' ? null : new DOMMatrixReadOnly(shift);
  return { x: box.left + box.width / 2 - (off?.e ?? 0), y: box.top + box.height / 2 - (off?.f ?? 0), r: Math.min(box.width, box.height) / 2 };
}

/** the drop under the panel, the panel's own ground given to it; every read comes before the first write */
function stage(panel: HTMLElement, at: Point, parts: string, closing: boolean) {
  const host = panel.parentElement!, h = host.getBoundingClientRect(), b = panel.getBoundingClientRect();
  const far = Math.hypot(Math.max(at.x - b.left, b.right - at.x), Math.max(at.y - b.top, b.bottom - at.y)) + 8;
  const mid = Math.atan2(b.top + b.height / 2 - at.y, b.left + b.width / 2 - at.x) * 180 / Math.PI - 90; // the glare is painted at the disc's foot
  const scrim = panel.previousElementSibling, under = scrim?.previousElementSibling;
  const ground = under?.matches('.ground') ? under : null; // a screen with an opaque ground of its own: the drop is that ground while it moves
  const span = Math.max(1, far - at.r);
  const pieces = [...panel.querySelectorAll<HTMLElement>(parts)].map((el) => {
    const r = el.getBoundingClientRect(), dx = at.x - (r.left + r.width / 2), dy = at.y - (r.top + r.height / 2), d = Math.hypot(dx, dy) || 1;
    const edge = Math.hypot(Math.max(at.x - r.left, r.right - at.x), Math.max(at.y - r.top, r.bottom - at.y));
    // when the wave has passed the whole of it (capped: a far corner is reached only at the very end)
    const reached = Math.min(OPEN * 0.4, OPEN * (1 - Math.cbrt(1 - Math.min(1, Math.max(0, (edge - at.r) / span)))));
    return { el, reached, toward: `translate3d(${(dx / d) * 16}px, ${(dy / d) * 16}px, 0) scale(.96)`, hero: el.matches('[data-iris-to]') };
  });

  style();
  const drop = document.createElement('i'), glare = document.createElement('i');
  drop.className = 'o3-drop'; drop.setAttribute('aria-hidden', 'true');
  drop.style.left = `${at.x - h.left}px`; drop.style.top = `${at.y - h.top}px`;
  drop.append(glare);
  panel.before(drop);
  panel.style.background = 'transparent';
  const run: Run = { panel, drop, live: [], closing };
  runs.set(panel, run);
  if (ground) play(run, ground, { opacity: [0, 0] }, { duration: OPEN });
  return { run, glare, pieces, mid, small: `scale(${at.r / CORE})`, whole: `scale(${far / CORE})` };
}

/** at rest: the panel has its ground back, nothing of ours is left */
function settle(run: Run) {
  for (const a of run.live) a.cancel();
  run.drop.remove();
  run.panel.style.removeProperty('background');
  if (runs.get(run.panel) === run) runs.delete(run.panel);
}

/** the button catches the drop: it gives a little, one ripple goes on out from its rim */
function land(i: Iris, at: Point) {
  haptic.tap();
  const ring = document.createElement('i');
  ring.className = 'o3-ring'; ring.setAttribute('aria-hidden', 'true');
  ring.style.cssText = `left:${at.x - at.r}px;top:${at.y - at.r}px;width:${2 * at.r}px;height:${2 * at.r}px`;
  document.body.append(ring);
  const gone = () => ring.remove();
  ring.animate({ transform: ['scale(1)', 'scale(1.7)'], opacity: [0.4, 0] }, { duration: 420, easing: OUT, fill: 'both' }).finished.then(gone, gone);
  if (i.el?.isConnected) i.el.animate([{ transform: 'scale(1)' }, { transform: 'scale(.94)', offset: 0.3 }, { transform: 'scale(1)' }], { duration: motion().spring, easing: 'ease-out' });
}

/** the drop is home: it and the run go (what it animated holds its end until the Sheet takes the screen away) */
function caught(run: Run, a: Animation, i: Iris, at: Point) {
  a.addEventListener('finish', () => {
    run.drop.remove();
    if (runs.get(run.panel) === run) runs.delete(run.panel);
    land(i, at);
  });
  return a;
}

/** The opening. parts: what comes up with the wave (a selector inside the panel); returns its clock: the Sheet may
 *  cancel that at any moment without the picture jumping, fall() takes it from the frame on screen. */
export function rise(panel: HTMLElement, i: Iris, parts = ':scope > .body, :scope > .foot'): Animation {
  const was = runs.get(panel);
  if (was) settle(was);
  const { run, glare, pieces, mid, small, whole } = stage(panel, i, parts, false);
  const m = motion();
  run.main = play(run, run.drop, { transform: [small, whole] }, { duration: OPEN, easing: OUT });
  play(run, glare, { transform: [`rotate(${mid - TURN}deg)`, `rotate(${mid + TURN}deg)`] }, { duration: OPEN, easing: OUT });
  for (const p of pieces) {
    play(run, p.el, { opacity: [0, 1] }, { duration: 140, delay: p.reached, easing: 'ease-out' });
    play(run, p.el, { transform: [p.hero ? 'scale(.72)' : p.toward, 'none'] }, { duration: p.hero ? 360 : 260, delay: p.reached, easing: p.hero ? m.easeBounce : m.easeSpring });
  }
  void Promise.all(run.live.map((a) => a.finished)).then(() => { if (!run.closing) settle(run); }, () => {});
  const clock = new Animation(new KeyframeEffect(null, null, { duration: OPEN }));
  clock.play();
  return clock;
}

/** Back. Mid-opening: the same frames the other way; at rest: the parts go and the drop gathers into the button. */
export function fall(panel: HTMLElement, i: Iris, parts = ':scope > .body, :scope > .foot'): Animation {
  const was = runs.get(panel);
  if (was?.main?.playState === 'running' && !was.closing) {
    was.closing = true;
    for (const a of was.live) a.reverse();
    return caught(was, was.main, i, i);
  }
  if (was) settle(was);
  const at = home(i);
  const { run, glare, pieces, mid, small, whole } = stage(panel, at, parts, true);
  const a = play(run, run.drop, { transform: [whole, small] }, { duration: SHUT, easing: IN });
  play(run, run.drop, { opacity: [1, 0] }, { duration: SHUT * 0.25, delay: SHUT * 0.75, easing: 'ease-in' }); // the button shows through as it arrives
  play(run, glare, { transform: [`rotate(${mid + TURN}deg)`, `rotate(${mid - TURN}deg)`] }, { duration: SHUT, easing: IN });
  for (const p of pieces) play(run, p.el, { opacity: [1, 0], transform: ['none', p.hero ? 'scale(.8)' : p.toward] }, { duration: 120, easing: motion().easeIn });
  return caught(run, a, i, at);
}

/** reduced motion: the screen (its ground, scrim and panel) in on a short fade (an action on the ground) */
export function calmIn(ground: HTMLElement) {
  if (!on || !matchMedia(STILL).matches) return;
  for (const el of [ground, ground.nextElementSibling, ground.nextElementSibling?.nextElementSibling]) el?.animate({ opacity: [0, 1] }, { duration: 120, easing: 'ease-out' });
}

if (on) {
  // the assistant: its sphere, greeting, ready questions (or the conversation whole) and the bar
  const parts = (el: HTMLElement) => (el.querySelector('[data-iris-to]') ? '[data-iris-to], .greeting, .suggestions, .gem, :scope > .foot' : undefined);
  kri.open = (el, i) => rise(el, i, parts(el));
  kri.shut = (el, i) => fall(el, i, parts(el));
  kri.calm = (panel, done) => {
    const scrim = panel.previousElementSibling, under = scrim?.previousElementSibling;
    const out = [panel, scrim, under?.matches('.ground') ? under : null].map((el) => el?.animate({ opacity: [1, 0] }, { duration: 120, easing: 'ease-in', fill: 'forwards' }));
    out[0]!.onfinish = done;
  };
}
