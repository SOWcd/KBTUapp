// The assistant's opening out of what was tapped (its round button, or the icon of an "Ask AI" row) and its Back: the
// look the owner picked (Dec 25). In the assistant's chunk: the start chunk carries only the hook (sheets.ts `kri`).
// A drop of the screen's own ground with the light obeying one law both ways. Opening: the rim is brightest where it
// leaves the button and thins out as the wave spreads, gone before the screen's corners; the drop shades the page
// ahead of it, so it is a body above the page; a second, fainter ripple follows it across the new ground while the
// parts come up from the button's side. Back: the parts are drawn toward the button, the farthest first, the rim
// brightens as the drop tightens, the button catches it on a spring and two ripples leave its rim.
// A few discs painted once, then only scaled and faded: nothing is clipped, laid out or blurred per frame. Back during
// the opening runs the frame on screen backwards. Reduced motion and power saving: a 120 ms fade.
import { kri, type Iris } from '../lib/state/sheets';
import { haptic } from '../lib/tg';
import { lean } from '../lib/lean';
import { calm } from './fold';
import { motion } from './motion';

// the wave: out on 1 - (1 - t)^3 exactly (this curve is that polynomial), so the moment it reaches a point is known
const OPEN = 380, OUT = 'cubic-bezier(.3333, 1, .6667, 1)';
const WAKE = 540;            // the second ripple trails the wave on the same curve, slower: it never leaves the drop
// slow off the mark (the parts leave first), eased out into the button: an ease-in close hits it
const SHUT = 380, IN = 'cubic-bezier(.55, 0, .15, 1)';
const BOX = 240, CORE = 192; // a disc as painted: its box's half, and how much of that is the solid ground
const TURN = 35;             // the glare slides this far (deg) either side of the way to the screen's middle

type Point = Pick<Iris, 'x' | 'y' | 'r'>;
type Run = { panel: HTMLElement; made: HTMLElement[]; live: Animation[]; main?: Animation; closing: boolean };
const runs = new WeakMap<HTMLElement, Run>();

// the discs' paint, set as the chunk loads: a new sheet of rules in the opening's first frame restyled the page there
const css = document.createElement('style');
css.textContent = `
.kri-drop, .kri-drop i, .kri-wake, .kri-ring { position: absolute; border-radius: 50%; pointer-events: none; will-change: transform, opacity; }
.kri-drop, .kri-wake { z-index: var(--z-sheet); width: ${2 * BOX}px; height: ${2 * BOX}px; margin: ${-BOX}px 0 0 ${-BOX}px;
  --rim: rgb(255 255 255 / .78); --light: rgb(255 255 255 / .18); --shade: rgb(0 0 0 / .4); --wake: rgb(255 255 255 / .2); }
html[data-theme='light'] :is(.kri-drop, .kri-wake) { --rim: rgb(255 255 255 / .95); --light: rgb(0 0 0 / .16); --shade: rgb(0 0 0 / .1); --wake: rgb(0 0 0 / .1); }
.kri-drop i { inset: 0; }
.kri-core { background: radial-gradient(closest-side, var(--bg) 79.6%, var(--shade) 80.4%, transparent 100%); }
.kri-rim { background: radial-gradient(closest-side, transparent 78.8%, var(--rim) 80.3%, var(--light) 82%, transparent 90%); }
.kri-rim > i { background: radial-gradient(closest-side, transparent 79.4%, rgb(255 255 255 / .95) 80.4%, transparent 84%);
  -webkit-mask: conic-gradient(transparent 28%, #000 50%, transparent 72%); mask: conic-gradient(transparent 28%, #000 50%, transparent 72%); }
.kri-wake { background: radial-gradient(closest-side, transparent 62%, var(--wake) 72.5%, transparent 75%); }
.kri-ring { position: fixed; z-index: var(--z-nav); box-shadow: inset 0 0 0 1.5px var(--text); }`;
document.head.append(css);

const play = (run: Run, el: Element, frames: PropertyIndexedKeyframes, opts: KeyframeAnimationOptions) => {
  const a = el.animate(frames, { fill: 'both', ...opts });
  run.live.push(a);
  return a;
};
const el = (name: string) => { const e = document.createElement('i'); e.className = name; e.setAttribute('aria-hidden', 'true'); return e; };

/** where the button is now, its bar at rest: the bar comes back under the drop in the frame Back is pressed (ui/Sheet)
 *  and stands there, it does not slide in beside the drop on a clock of its own; gone from the page: where it was */
function home(i: Iris): Point {
  for (const a of i.el?.parentElement?.getAnimations() ?? []) if (a instanceof CSSTransition) a.finish();
  const box = i.el?.isConnected ? i.el.getBoundingClientRect() : null;
  if (!box?.width || !box.height) return i;
  return { x: box.left + box.width / 2, y: box.top + box.height / 2, r: Math.min(box.width, box.height) / 2 };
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

  const drop = el('kri-drop'), core = el('kri-core'), rim = el('kri-rim'), glare = el(''), wake = el('kri-wake');
  const made = closing || lean() ? [drop] : [drop, wake]; // the second ripple: only on the way out of the button, and one screen-wide layer less on a weak phone
  for (const d of made) { d.style.left = `${at.x - h.left}px`; d.style.top = `${at.y - h.top}px`; }
  rim.append(glare); drop.append(core, rim);
  panel.before(...made);
  panel.style.background = 'transparent';
  panel.style.setProperty('--status-ground', 'var(--bg)'); // the drop covers the scrim: the Home Screen strip never dims for it (lib/statusColor.ts)
  const run: Run = { panel, made, live: [], closing };
  runs.set(panel, run);
  if (ground) play(run, ground, { opacity: [0, 0] }, { duration: OPEN });
  return { run, drop, core, rim, glare, wake, pieces, mid, small: `scale(${at.r / CORE})`, whole: `scale(${far / CORE})` };
}

/** at rest: the panel has its ground back, nothing of ours is left */
function settle(run: Run) {
  for (const a of run.live) a.cancel();
  for (const m of run.made) m.remove();
  run.panel.style.removeProperty('background');
  run.panel.style.removeProperty('--status-ground');
  if (runs.get(run.panel) === run) runs.delete(run.panel);
}

/** the button catches the drop: it gives and springs back, two ripples go on out from its rim */
function land(i: Iris, at: Point) {
  haptic.tap();
  for (const [to, from, ms, delay] of [[1.75, 0.5, 440, 0], [2.5, 0.22, 620, 70]]) {
    const ring = el('kri-ring');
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
    return caught(was, was.main, i, home(i));
  }
  if (was) settle(was);
  const at = home(i);
  const { run, drop, core, rim, glare, pieces, mid, small, whole } = stage(panel, at, parts, true);
  const a = play(run, drop, { transform: [whole, small] }, { duration: SHUT, easing: IN });
  play(run, core, { opacity: [1, 0] }, { duration: SHUT * 0.25, delay: SHUT * 0.75, easing: 'ease-in' }); // the button shows through as it arrives
  play(run, rim, { opacity: [0, 0.55, 1], offset: [0, 0.45, 1] }, { duration: SHUT }); // gathered: the same light on a shorter line
  play(run, glare, { transform: [`rotate(${mid + TURN}deg)`, `rotate(${mid - TURN}deg)`] }, { duration: SHUT, easing: IN });
  // the farthest first, out fast, then soft: each is all but gone before the rim uncovers the page under it
  for (const p of pieces) play(run, p.el, { opacity: [1, 0], transform: ['none', p.hero ? p.toward(30, 0.78) : p.toward(26, 0.93)] }, { duration: 110, delay: 50 * (1 - p.away), easing: 'ease-out' });
  return caught(run, a, i, at);
}

/** calm(): the screen (its ground, scrim and panel) in on a short fade (an action on the ground) */
export function calmIn(ground: HTMLElement) {
  if (!calm()) return;
  for (const el of [ground, ground.nextElementSibling, ground.nextElementSibling?.nextElementSibling]) el?.animate({ opacity: [0, 1] }, { duration: 120, easing: 'ease-out' });
}

// the assistant: its sphere, greeting, ready questions (or the conversation whole) and the bar
const parts = (panel: HTMLElement) => (panel.querySelector('[data-iris-to]') ? '[data-iris-to], .greeting, .suggestions, .gem, :scope > .foot' : undefined);
kri.open = (panel, i) => rise(panel, i, parts(panel));
kri.shut = (panel, i) => fall(panel, i, parts(panel));
// the drop lies in the page, not in the panel: a screen taken away in the middle (the account ended, or a webview hidden
// meanwhile lost the animation's end) left it over everything
kri.gone = (panel) => { const was = runs.get(panel); if (was) settle(was); };
kri.calm = (panel, done) => {
  kri.gone!(panel); // power saving came on mid-opening
  const scrim = panel.previousElementSibling, under = scrim?.previousElementSibling;
  const out = [panel, scrim, under?.matches('.ground') ? under : null].map((el) => el?.animate({ opacity: [1, 0] }, { duration: 120, easing: 'ease-out', fill: 'forwards' })); // (ease-in dropped the last third in one frame)
  out[0]!.onfinish = done;
};
