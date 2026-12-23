// How a screen opens over the tabs and goes back (look 1, `?open=1`): the button that was pressed lets go a drop of
// glass, the drop swells into the whole screen with the screen's own content laid out inside it, and the page behind
// steps back; Back is the same thing inwards, the drop lands on the button and the button gives under it.
//
// Any screen on ui/Sheet can have it: `const door = rise()` in its script, `<Sheet {door} full ...>`. An element marked
// `data-iris-to` in it is the hero: the button's glyph turns into it on the way.
//
// One number runs all of it: p, 0 the button, 1 the screen, on a spring. Every layer is a function of p alone, so Back,
// a second tap or a third at any moment starts a new spring from the p and the speed of that frame: nothing jumps.
// Transform and opacity only, all of it handed to the compositor at once: no script runs while it moves. The drop is
// drawn from plain pieces (four discs and a few slabs a layer, each only moved and scaled), so its corners and its rim
// keep their true size at any size of the drop, with no clip and no repaint. It lies under the content, which stays
// inside it by its layout: no mask either.
import { haptic, tg } from '../lib/tg';
import { takeIris } from '../lib/state/sheets';
import { theme } from '../lib/state/theme.svelte';
import { close } from '../lib/state/ui.svelte';
import { calm } from './fold';

/** what ui/Sheet asks of a screen's own opening: both return the animation that ends with it; end: the sheet is gone */
export type Door = { open(panel: HTMLElement, scrim: HTMLElement): Animation; shut(panel: HTMLElement, scrim: HTMLElement): Animation; end(): void };
type Spot = { x: number; y: number; r: number; el?: HTMLElement };
type Part = { el: Element; x: number; y: number; w: number };

const STEP = 1000 / 60;
const PAGE = '.sheet, .pane, section.tab.on, [data-page]'; // what can lie under a screen (as ui/Pane)
const DISC = 96, SLAB = 100, EDGE = 16, CORNER = 46, OVER = 18; // px: the pieces' own sizes, an edge's width, the screen's corner, how far the drop ends past the screen's edges

// shortcut: a link switch kept for the session, not a setting; goes with the losing looks once the owner has picked
const chosen = (() => {
  try {
    const q = new URLSearchParams(location.search).get('open') ?? /^open(\d)$/.exec(tg.startParam)?.[1];
    if (q != null) sessionStorage.setItem('kbtu.open', q);
    return sessionStorage.getItem('kbtu.open') === '1';
  } catch { return false; }
})();
// where the finger last was: a screen opened from a row or a menu has no round button, it comes out from under the finger
let tapped: { x: number; y: number; t: number } | null = null;
if (chosen) addEventListener('pointerdown', (e) => { tapped = { x: e.clientX, y: e.clientY, t: performance.now() }; }, { capture: true, passive: true });

const mix = (a: number, b: number, k: number) => a + (b - a) * k;
const unit = (x: number) => Math.min(1, Math.max(0, x));
const ease = (x: number) => { const k = unit(x); return k * k * (3 - 2 * k); };

/** p, a frame at a time, from where it is (p, v per second) to rest */
function spring(p: number, v: number, open: boolean): { p: number[]; v: number[] } {
  // aimed a hair past the button: it arrives still moving, softly, and the button takes the rest (no long crawl to 0)
  const w = open ? 16 : 17, to = open ? 1 : -0.015, dt = STEP / 8000, ps = [p], vs = [v];
  while (ps.length < 90) {
    for (let i = 0; i < 8; i++) { v += (w * w * (to - p) - 2 * w * v) * dt; p += v * dt; }
    if (open ? p > 0.998 && v < 0.1 : p <= 0) break;
    ps.push(p); vs.push(v);
  }
  ps.push(open ? 1 : 0); vs.push(0);
  return { p: ps, v: vs };
}

/** the drop at p, on a screen of W x H: up first, then wide, as a drop pulled out of the glass */
function drop(p: number, at: Spot, W: number, H: number) {
  const q = unit(p), fx = q ** 1.08, fy = 1 - (1 - q) ** 1.35;
  const l = mix(at.x - at.r, 0, fx), r = mix(at.x + at.r, W, fx), t = mix(at.y - at.r, 0, fy), b = mix(at.y + at.r, H, fy);
  return { q, fx, fy, l, r, t, b, round: Math.min((r - l) / 2, (b - t) / 2, mix(at.r, CORNER, ease(q * 2.5))) };
}
type Drop = ReturnType<typeof drop>;

// the drop's layers, bottom first: the rim, lit from the top left; the glass's thickness; the screen's own ground.
// grow: how far past the drop's edge (px); shift: down and right, so the thickness is widest on the lit side
const LAYERS = [
  { name: 'rim', grow: () => 1.3, shift: () => 0 },
  { name: 'glass', grow: () => 0, shift: () => 0 },
  { name: 'deep', grow: (q: number) => -1 - 3 * Math.sin(Math.PI * q), shift: (q: number) => 0.6 + 1.6 * Math.sin(Math.PI * q) },
  { name: 'ground', grow: (q: number) => -2 - 6 * Math.sin(Math.PI * q), shift: (q: number) => 1 + 3 * Math.sin(Math.PI * q) },
];
const PAINT = {
  dark: { hi: '#FFFFFF', mid: '#8E8E93', lo: '#48484A', glass: '#2C2C2E', deep: '#161617' },
  light: { hi: '#FFFFFF', mid: '#C7C7CC', lo: '#AEAEB2', glass: '#FFFFFF', deep: '#F9F9FB' },
};
const SLABS = [4, 4, 4, 3]; // of each layer
/** a layer's pieces at one moment: its slabs, then the corners, the lit one on top. Only the ground is filled; of the
 *  layers under it nothing but their edges ever shows, and WebKit would paint each of them whole, screen upon screen */
function pieces(d: Drop, grow: number, shift: number, filled: boolean): string[] {
  const o = OVER * d.q + grow, l = d.l - o + shift, r = d.r + o + shift, t = d.t - o + shift, b = d.b + o + shift, c = Math.max(1, d.round + grow);
  const slab = (x: number, y: number, w: number, h: number) => `translate(${x}px,${y}px) scale(${Math.max(0, w) / SLAB},${Math.max(0, h) / SLAB})`;
  const disc = (x: number, y: number) => `translate(${x - c}px,${y - c}px) scale(${(2 * c) / DISC})`;
  const w = r - l - 2 * c, h = b - t - 2 * c, e = Math.min(c, EDGE);
  return [...(filled ? [slab(l, t + c - 1, r - l, h + 2), slab(l + c, t, w, c), slab(l + c, b - c, w, c)]
    : [slab(l, t + c, e, h), slab(l + c, t, w, e), slab(r - e, t + c, e, h), slab(l + c, b - e, w, e)]),
    disc(r - c, b - c), disc(r - c, t + c), disc(l + c, b - c), disc(l + c, t + c)];
}
function paint(name: string, i: number, slabs: number): string {
  const c = PAINT[theme.current === 'light' ? 'light' : 'dark'];
  if (name === 'ground') return 'var(--bg)';
  if (name !== 'rim') return name === 'glass' ? c.glass : c.deep;
  const grad = (...to: string[]) => `linear-gradient(to bottom right, ${to})`;
  return i < 2 ? grad(c.hi, c.mid) : i < slabs ? grad(c.mid, c.lo) // left and top; right and bottom
    : [c.lo, c.mid, c.mid, grad(`${c.hi} 30%`, `${c.mid} 60%`, c.lo)][i - slabs];
}

/** the screen's hero and the blocks around it, top to bottom; no hero: its body and its footer whole */
function partsOf(panel: HTMLElement): { hero: Part | null; rest: Part[] } {
  const base = panel.getBoundingClientRect(), mark = panel.querySelector('[data-iris-to]');
  const part = (el: Element): Part => { const b = el.getBoundingClientRect(); return { el, x: b.left - base.left + b.width / 2, y: b.top - base.top + b.height / 2, w: b.width && b.height && b.bottom > base.top && b.top < base.bottom ? b.width : 0 }; };
  const rest: Element[] = mark ? [] : [...panel.children];
  for (let n = mark; n && n !== panel; n = n.parentElement) for (const s of n.parentElement!.children) if (s !== n) rest.push(s);
  return { hero: mark && part(mark), rest: rest.filter((el) => !el.matches('[aria-hidden="true"]')).map(part).filter((p) => p.w).sort((a, b) => a.y - b.y) };
}

/** a drop on its way back, for the screen reopened under it to take over */
let homing: { el?: HTMLElement; take: () => [number, number] } | null = null;

export function rise(): Door | undefined {
  if (!chosen) return;
  const from: Spot = takeIris() ?? (tapped && performance.now() - tapped.t < 1500 ? { x: tapped.x, y: tapped.y, r: 22 } : { x: innerWidth / 2, y: innerHeight - 40, r: 22 });
  const dock = from.el?.closest<HTMLElement>('.dock');
  let root: HTMLElement | null = null, parts: ReturnType<typeof partsOf>, at: Spot, W = 0, H = 0, page: Element | null = null;
  let runs: Animation[] = [], path = { p: [0], v: [0] }, back = false, handed = false, el: HTMLElement;
  let flat: HTMLElement[] = []; // the glass on the screen: no live blur while it moves (on the plain ground it shows the same)

  /** the bar stays where it is, under the drop (ui/Nav slides it away for every other sheet), and draws nothing while covered */
  const bar = (visibility: string) => { if (dock) Object.assign(dock.style, { transition: 'none', transform: 'none', visibility }); };
  /** p and its speed at this frame */
  function now(): [number, number] {
    const i = Math.min(path.p.length - 1, Math.max(0, Number(runs[0]?.currentTime ?? 0) / STEP)), a = Math.floor(i), b = Math.ceil(i);
    return [mix(path.p[a], path.p[b], i - a), mix(path.v[a], path.v[b], i - a)];
  }
  /** nothing of the flight is left on the page */
  function still() {
    removeEventListener('click', again, true);
    for (const a of runs) a.cancel();
    runs = [];
    root?.remove(); root = null;
    el.style.background = '';
    for (const g of flat) { g.style.removeProperty('backdrop-filter'); g.style.removeProperty('-webkit-backdrop-filter'); }
    flat = [];
  }
  /** the same spot tapped while it moves turns it round: the button is under the screen then, so the tap is caught here */
  function again(e: MouseEvent) {
    if (!e.isTrusted || Math.hypot(e.clientX - from.x, e.clientY - from.y) > from.r + 8 || (back && !from.el)) return;
    e.stopPropagation(); e.preventDefault();
    if (back) from.el!.click(); else close();
  }

  // from the first tap on: the second can come before the screen has had its first layout
  if (from.el && !calm()) addEventListener('click', again, true);

  function build(panel: HTMLElement, scrim: HTMLElement) {
    const box = panel.getBoundingClientRect();
    W = box.width; H = box.height;
    at = { ...from, x: from.x - box.left, y: from.y - box.top };
    parts = partsOf(panel);
    page = null;
    for (let n = scrim.previousElementSibling; n && !page; n = n.previousElementSibling) if (n.matches(PAGE) && (n as HTMLElement).style.visibility !== 'hidden') page = n;
    root = document.createElement('div');
    root.className = 'rise';
    root.setAttribute('aria-hidden', 'true');
    root.style.cssText = 'position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:var(--z-sheet)';
    LAYERS.forEach(({ name }, n) => { for (let i = 0; i < SLABS[n] + 4; i++) {
      const flat = i < SLABS[n], p = document.createElement('i'), s = flat ? SLAB : DISC;
      p.style.cssText = `position:absolute;left:0;top:0;width:${s}px;height:${s}px;transform-origin:0 0;border-radius:${flat ? 0 : '50%'};background:${paint(name, i, SLABS[n])}`;
      root!.append(p);
    } });
    const glyph = from.el?.querySelector('svg')?.cloneNode(true) as SVGElement | undefined;
    if (glyph) { glyph.style.cssText = `position:absolute;left:${at.x - 12}px;top:${at.y - 12}px;width:24px;height:24px;color:var(--text)`; root.append(glyph); }
    scrim.after(root);
    panel.style.background = 'none'; // the drop is its ground on the way
    flat = [...panel.querySelectorAll<HTMLElement>('.glass')];
    for (const g of flat) { g.style.setProperty('backdrop-filter', 'none'); g.style.setProperty('-webkit-backdrop-filter', 'none'); }
  }

  /** every layer's way along the spring, handed over at once */
  function run(scrim: HTMLElement, p: number, v: number): Animation {
    const old = runs;
    path = spring(p, v, !back);
    // every other frame is handed over, the compositor draws the ones between: half the work on the tap's own frame
    const end = path.p.length - 1, keys = path.p.map((_, k) => k).filter((k) => k % 2 === 0 || k === end), offset = keys.map((k) => k / end);
    const way = keys.map((k) => drop(path.p[k], at, W, H)), time = { duration: end * STEP, fill: 'both' } as const;
    const go = (target: Element, frame: (d: Drop) => Keyframe) => { runs.push(target.animate(way.map((d, k) => ({ ...frame(d), offset: offset[k] })), time)); };
    runs = [];
    const bits = [...root!.children], pics = bits.filter((b) => b.tagName === 'I'), { hero, rest } = parts;
    let k0 = 0;
    LAYERS.forEach((layer, n) => {
      const all = way.map((d) => pieces(d, layer.grow(d.q), layer.shift(d.q), layer.name === 'ground'));
      for (let i = 0; i < SLABS[n] + 4; i++) runs.push(pics[k0++].animate(all.map((f, k) => ({ transform: f[i], offset: offset[k] })), time));
    });
    go(root!, (d) => ({ opacity: ease(d.q / 0.018) })); // clear at the button, the real one is under it; as one, or its pieces show through each other
    // the glyph and the hero go one way, the first turning into the second
    const x = (d: Drop) => mix(at.x, hero?.x ?? W / 2, d.fx), y = (d: Drop) => mix(at.y, hero?.y ?? H * 0.4, d.fy);
    const glyph = bits[pics.length];
    if (glyph) go(glyph, (d) => ({ transform: `translate(${x(d) - at.x}px,${y(d) - at.y}px) scale(${1 + 3 * d.q}) rotate(${90 * d.q}deg)`, opacity: 1 - ease((d.q - 0.02) / 0.17) }));
    if (hero) go(hero.el, (d) => ({ transform: `translate(${x(d) - hero.x}px,${y(d) - hero.y}px) scale(${mix(34 / hero.w, 1, d.fx)})`, opacity: ease((d.q - 0.1) / 0.26) }));
    // the rest keeps its place in the screen as the screen grows, and comes up block after block
    rest.forEach((c, i) => {
      const late = 0.3 + 0.2 * (i / Math.max(1, rest.length - 1));
      go(c.el, (d) => ({ transform: `translate(${mix(d.l, d.r, c.x / W) - c.x}px,${mix(d.t, d.b, c.y / H) - c.y}px) scale(${(d.r - d.l) / W})`, opacity: ease((d.q - late) / 0.42) }));
    });
    go(scrim, (d) => ({ opacity: d.q }));
    if (page) go(page, (d) => ({ transform: `scale(${1 - 0.07 * d.q})` }));
    for (const a of old) a.cancel(); // after the new ones are on: no frame between
    addEventListener('click', again, true);
    return runs[0];
  }

  /** less motion asked, or power saving: a short fade */
  function fade(panel: HTMLElement, scrim: HTMLElement): Animation {
    const o = back ? Number(getComputedStyle(panel).opacity) : 0, time = { duration: back ? 120 : 140, easing: 'ease-out', fill: back ? 'forwards' : 'none' } as const;
    for (const a of runs) a.cancel();
    runs = [panel.animate({ opacity: [o, back ? 0 : 1] }, time)];
    if (back) runs.push(scrim.animate({ opacity: [o, 0] }, time));
    return runs[0];
  }

  return {
    open(panel, scrim) {
      el = panel; back = false;
      if (calm()) return fade(panel, scrim);
      // off the button at once: the tap's own frame shows a drop already moving
      const [p, v] = homing && homing.el === from.el ? homing.take() : [0.03, 5];
      bar('visible');
      build(panel, scrim);
      const a = run(scrim, p, v);
      a.addEventListener('finish', () => { if (!back) { still(); bar('hidden'); } });
      return a;
    },
    shut(panel, scrim) {
      back = true;
      if (calm()) { if (root) still(); return fade(panel, scrim); }
      let [p, v] = [1, -1.5];
      bar('visible');
      if (root) [p, v] = now();
      else {
        const b = from.el?.isConnected ? from.el.getBoundingClientRect() : null; // where the button is now
        if (b?.width) Object.assign(from, { x: b.left + b.width / 2, y: b.top + b.height / 2, r: Math.min(b.width, b.height) / 2 });
        build(panel, scrim);
      }
      const a = run(scrim, p, v);
      const mine = homing = { el: from.el, take: () => { const s = now(); homing = null; handed = true; still(); panel.style.visibility = scrim.style.visibility = 'hidden'; a.onfinish?.(new AnimationPlaybackEvent('finish')); return s; } };
      a.addEventListener('finish', () => {
        if (homing === mine) homing = null;
        haptic.tap();
        from.el?.animate({ transform: ['scale(1)', 'scale(.93)', 'scale(1.03)', 'scale(1)'], offset: [0, 0.25, 0.6, 1] }, { duration: 420, easing: 'cubic-bezier(.3, .7, .4, 1)' });
      });
      return a;
    },
    end() {
      removeEventListener('click', again, true);
      if (el) still();
      if (homing?.el === from.el) homing = null;
      if (dock && !handed) for (const k of ['transition', 'transform', 'visibility']) dock.style.removeProperty(k); // (handed over: the new drop holds the bar)
    },
  };
}
