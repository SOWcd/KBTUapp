// A second look of the assistant's opening and Back, shown only with ?open=a in the address (kept for the session; in
// Telegram the start link ?startapp=opena) until the owner picks: ui/drop.ts stays the default, untouched.
// The same drop, with the light obeying one law both ways. Opening: the rim is brightest where it leaves the button
// and thins out as the wave spreads, gone before the screen's corners; the drop shades the page ahead of it, so it is
// a body above the page; a second, fainter ripple follows it across the new ground while the parts come up from the
// button's side. Back: the parts are drawn toward the button, the farthest first, the rim brightens as the drop
// tightens, the button catches it on a spring and two ripples leave its rim.
// A few discs painted once, then only scaled and faded: nothing is clipped, laid out or blurred per frame. Reduced
// motion and power saving keep drop.ts's 120 ms fade.
// shortcut: its own copy of drop.ts's staging, not a shared one: the look that loses the pick is deleted whole
import { kri, type Iris } from '../lib/state/sheets';
import { haptic, tg } from '../lib/tg';
import { motion } from './motion';

// the wave: out on 1 - (1 - t)^3 exactly (this curve is that polynomial), so the moment it reaches a point is known
const OPEN = 380, OUT = 'cubic-bezier(.3333, 1, .6667, 1)';
const WAKE = 620;            // the second ripple trails the wave on the same curve, slower: it never leaves the drop
// slow off the mark (the parts leave first), eased out into the button: an ease-in close hits it
const SHUT = 340, IN = 'cubic-bezier(.55, 0, .15, 1)';
const BOX = 240, CORE = 192; // a disc as painted: its box's half, and how much of that is the solid ground
const TURN = 35;             // the glare slides this far (deg) either side of the way to the screen's middle

type Point = Pick<Iris, 'x' | 'y' | 'r'>;
type Run = { panel: HTMLElement; made: HTMLElement[]; live: Animation[]; main?: Animation; closing: boolean };
const runs = new WeakMap<HTMLElement, Run>();

let styled = false;
function style() {
  if (styled) return;
  styled = true;
  const s = document.createElement('style');
  s.textContent = `
.kra, .kra i, .kra-ring { position: absolute; border-radius: 50%; pointer-events: none; will-change: transform, opacity; }
.kra { z-index: var(--z-sheet); width: ${2 * BOX}px; height: ${2 * BOX}px; margin: ${-BOX}px 0 0 ${-BOX}px;
  --rim: rgb(255 255 255 / .78); --light: rgb(255 255 255 / .18); --shade: rgb(0 0 0 / .4); --wake: rgb(255 255 255 / .2); }
html[data-theme='light'] .kra { --rim: rgb(255 255 255 / .95); --light: rgb(0 0 0 / .16); --shade: rgb(0 0 0 / .1); --wake: rgb(0 0 0 / .1); }
.kra i { inset: 0; }
.kra-core { background: radial-gradient(closest-side, var(--bg) 79.6%, var(--shade) 80.4%, transparent 100%); }
.kra-rim { background: radial-gradient(closest-side, transparent 78.8%, var(--rim) 80.3%, var(--light) 82%, transparent 90%); }
.kra-rim > i { background: radial-gradient(closest-side, transparent 79.4%, rgb(255 255 255 / .95) 80.4%, transparent 84%);
  -webkit-mask: conic-gradient(transparent 28%, #000 50%, transparent 72%); mask: conic-gradient(transparent 28%, #000 50%, transparent 72%); }
.kra-wake { background: radial-gradient(closest-side, transparent 62%, var(--wake) 72.5%, transparent 75%); }
.kra-ring { position: fixed; z-index: var(--z-nav); box-shadow: inset 0 0 0 1.5px var(--text); }`;
  document.head.append(s);
}

const play = (run: Run, el: Element, frames: PropertyIndexedKeyframes, opts: KeyframeAnimationOptions) => {
  const a = el.animate(frames, { fill: 'both', ...opts });
  run.live.push(a);
  return a;
};
const el = (name: string) => { const e = document.createElement('i'); e.className = name; e.setAttribute('aria-hidden', 'true'); return e; };

/** where the button is now (its bar may be sliding back in); gone from the page: where it was */
function home(i: Iris): Point {
  const box = i.el?.isConnected ? i.el.getBoundingClientRect() : null;
  if (!box?.width || !box.height) return i;
  const shift = getComputedStyle(i.el!.parentElement!).transform;
  const off = shift === 'none' ? null : new DOMMatrixReadOnly(shift);
  return { x: box.left + box.width / 2 - (off?.e ?? 0), y: box.top + box.height / 2 - (off?.f ?? 0), r: Math.min(box.width, box.height) / 2 };
}

/** the drop and its wake under the panel, the panel's own ground given to the drop; every read comes before the first write */
function stage(panel: HTMLElement, at: Point, parts: string, closing: boolean) {
  const host = panel.parentElement!, h = host.getBoundingClientRect(), b = panel.getBoundingClientRect();
  const far = Math.hypot(Math.max(at.x - b.left, b.right - at.x), Math.max(at.y - b.top, b.bottom - at.y)) + 8;
  const mid = Math.atan2(b.top + b.height / 2 - at.y, b.left + b.width / 2 - at.x) * 180 / Math.PI - 90; // the glare is painted at the disc's foot
  const scrim = panel.previousElementSibling, under = scrim?.previousElementSibling;
  const ground = under?.matches('.ground') ? under : null; // a screen with an opaque ground of its own: the drop is that ground while it moves
  const span = Math.max(1, far - at.r);
  const pieces = [...panel.querySelectorAll<HTMLElement>(parts)].map((p) => {
    const r = p.getBoundingClientRect(), dx = at.x - (r.left + r.width / 2), dy = at.y - (r.top + r.height / 2), d = Math.hypot(dx, dy) || 1;
    const edge = Math.hypot(Math.max(at.x - r.left, r.right - at.x), Math.max(at.y - r.top, r.bottom - at.y));
    const away = Math.min(1, Math.max(0, (edge - at.r) / span)); // 0 at the button … 1 at the screen's far corner
    const hero = p.matches('[data-iris-to]');
    // reached: when the wave has passed the whole of it (capped: a far corner is reached only at the very end)
    return { el: p, away, hero, reached: Math.min(OPEN * 0.4, OPEN * (1 - Math.cbrt(1 - away))),
      toward: (px: number, scale: number) => `translate3d(${(dx / d) * px}px, ${(dy / d) * px}px, 0) scale(${scale})` };
  });

  style();
  const drop = el('kra'), core = el('kra-core'), rim = el('kra-rim'), glare = el(''), wake = el('kra kra-wake');
  for (const d of [drop, wake]) { d.style.left = `${at.x - h.left}px`; d.style.top = `${at.y - h.top}px`; }
  rim.append(glare); drop.append(core, rim);
  panel.before(drop, wake);
  panel.style.background = 'transparent';
  const run: Run = { panel, made: [drop, wake], live: [], closing };
  runs.set(panel, run);
  if (ground) play(run, ground, { opacity: [0, 0] }, { duration: OPEN });
  return { run, drop, core, rim, glare, wake, pieces, mid, small: `scale(${at.r / CORE})`, whole: `scale(${far / CORE})` };
}

/** at rest: the panel has its ground back, nothing of ours is left */
function settle(run: Run) {
  for (const a of run.live) a.cancel();
  for (const m of run.made) m.remove();
  run.panel.style.removeProperty('background');
  if (runs.get(run.panel) === run) runs.delete(run.panel);
}

/** the button catches the drop: it gives and springs back, two ripples go on out from its rim */
function land(i: Iris, at: Point) {
  haptic.tap();
  for (const [to, from, ms, delay] of [[1.75, 0.5, 440, 0], [2.5, 0.22, 620, 70]]) {
    const ring = el('kra-ring');
    ring.style.cssText = `left:${at.x - at.r}px;top:${at.y - at.r}px;width:${2 * at.r}px;height:${2 * at.r}px`;
    document.body.append(ring);
    const gone = () => ring.remove();
    ring.animate({ transform: ['scale(1)', `scale(${to})`], opacity: [from, 0] }, { duration: ms, delay, easing: OUT, fill: 'both' }).finished.then(gone, gone);
  }
  if (i.el?.isConnected) i.el.animate([{ transform: 'scale(1)' }, { transform: 'scale(.9)', offset: 0.22 }, { transform: 'scale(1.05)', offset: 0.58 }, { transform: 'scale(1)' }], { duration: 460, easing: 'ease-out' });
}

/** the drop is home: it and the run go (what it animated holds its end until the Sheet takes the screen away) */
function caught(run: Run, a: Animation, i: Iris, at: Point) {
  a.addEventListener('finish', () => {
    for (const m of run.made) m.remove();
    if (runs.get(run.panel) === run) runs.delete(run.panel);
    land(i, at);
  });
  return a;
}

/** The opening. parts: what comes up with the wave (a selector inside the panel); returns its clock: the Sheet may
 *  cancel that at any moment without the picture jumping, fall() takes it from the frame on screen. */
function rise(panel: HTMLElement, i: Iris, parts = ':scope > .body, :scope > .foot'): Animation {
  const was = runs.get(panel);
  if (was) settle(was);
  const { run, drop, rim, glare, wake, pieces, mid, small, whole } = stage(panel, i, parts, false);
  const m = motion();
  run.main = play(run, drop, { transform: [small, whole] }, { duration: OPEN, easing: OUT });
  play(run, rim, { opacity: [1, 0.8, 0], offset: [0, 0.4, 1] }, { duration: OPEN }); // spread thin: it never crawls into the corners
  play(run, glare, { transform: [`rotate(${mid - TURN}deg)`, `rotate(${mid + TURN}deg)`] }, { duration: OPEN, easing: OUT });
  play(run, wake, { transform: [small, whole] }, { duration: WAKE, easing: OUT });
  play(run, wake, { opacity: [0, 1, 0], offset: [0, 0.3, 1] }, { duration: WAKE });
  for (const p of pieces) {
    play(run, p.el, { opacity: [0, 1] }, { duration: 140, delay: p.reached, easing: 'ease-out' });
    play(run, p.el, { transform: [p.hero ? p.toward(24, 0.64) : p.toward(22, 0.95), 'none'] }, { duration: p.hero ? 460 : 340, delay: p.reached, easing: p.hero ? m.easeBounce : m.easeSpring });
  }
  void Promise.all(run.live.map((a) => a.finished)).then(() => { if (!run.closing) settle(run); }, () => {});
  const clock = new Animation(new KeyframeEffect(null, null, { duration: OPEN }));
  clock.play();
  return clock;
}

/** Back. Mid-opening: the same frames the other way; at rest: the parts are drawn in and the drop gathers into the button. */
function fall(panel: HTMLElement, i: Iris, parts = ':scope > .body, :scope > .foot'): Animation {
  const was = runs.get(panel);
  if (was?.main?.playState === 'running' && !was.closing) {
    was.closing = true;
    for (const a of was.live) a.reverse();
    return caught(was, was.main, i, i);
  }
  if (was) settle(was);
  const at = home(i);
  const { run, drop, core, rim, glare, wake, pieces, mid, small, whole } = stage(panel, at, parts, true);
  wake.remove();
  const a = play(run, drop, { transform: [whole, small] }, { duration: SHUT, easing: IN });
  play(run, core, { opacity: [1, 0] }, { duration: SHUT * 0.25, delay: SHUT * 0.75, easing: 'ease-in' }); // the button shows through as it arrives
  play(run, rim, { opacity: [0, 0.55, 1], offset: [0, 0.45, 1] }, { duration: SHUT }); // gathered: the same light on a shorter line
  play(run, glare, { transform: [`rotate(${mid + TURN}deg)`, `rotate(${mid - TURN}deg)`] }, { duration: SHUT, easing: IN });
  const ease = motion().easeIn;
  // the farthest first: each is gone before the rim comes back over it
  for (const p of pieces) play(run, p.el, { opacity: [1, 0], transform: ['none', p.hero ? p.toward(30, 0.78) : p.toward(26, 0.93)] }, { duration: 110, delay: 50 * (1 - p.away), easing: ease });
  return caught(run, a, i, at);
}

// the assistant: its sphere, greeting, ready questions (or the conversation whole) and the bar
const parts = (panel: HTMLElement) => (panel.querySelector('[data-iris-to]') ? '[data-iris-to], .greeting, .suggestions, .gem, :scope > .foot' : undefined);
function asked() {
  try {
    if (new URLSearchParams(location.search).get('open') === 'a' || tg.startParam === 'opena') sessionStorage.setItem('kbtu.open', 'a');
    return sessionStorage.getItem('kbtu.open') === 'a';
  } catch { return false; }
}
if (asked()) {
  const quiet = kri.calm;
  kri.open = (panel, i) => rise(panel, i, parts(panel));
  kri.shut = (panel, i) => fall(panel, i, parts(panel));
  kri.calm = (panel, done) => {
    const was = runs.get(panel);
    if (was) settle(was); // power saving came on mid-opening
    quiet?.(panel, done);
  };
}
