// The campus map's floor gestures (CampusMap.svelte): a drag along the floors' rail, or a sideways swipe on the map
// while it's zoomed out. The knob follows the finger while it drags (on the map: a page turn, the finger to the left
// goes a floor up); the floor changes on the let-go. The map owns the knob's place (kp) and the floor; this only
// works out where the finger puts them.
import { haptic } from '../../lib/tg';
import { motion } from '../../ui/motion';
import { calm } from '../../ui/fold';

type SwipeHost = {
  /** the floors on the rail, in order */
  floors: () => number[];
  /** the place on the rail of the lowest floor this map has: the end there (the 2023 plan has no basement) */
  first: () => number;
  cur: () => number;
  /** one floor's width on the rail, px */
  knobWidth: () => number;
  /** the stage's width, px */
  stageWidth: () => number;
  setKp: (p: number) => void;
  setDragging: (on: boolean) => void;
  goTo: (floor: number) => void;
  /** the knob springs back into its place (the jelly squash) */
  settle: () => void;
};
export type FloorSwipe = ReturnType<typeof floorSwipe>;

export function floorSwipe(host: SwipeHost) {
  let sw: { x0: number; y0: number; on: boolean; hist: [number, number][]; rail: boolean; k0: number; p: number; span: number } | null = null;
  let raf = 0;
  function start(px: number, py: number, rail = false) {
    cancelAnimationFrame(raf); raf = 0;
    const k0 = host.floors().indexOf(host.cur());
    sw = { x0: px, y0: py, on: false, hist: [], rail, k0, p: k0, span: 0 };
  }
  function paint() { raf = 0; if (sw) host.setKp(sw.p); }
  /** a finger moved: true once it's a floor swipe (the caller then neither pans nor taps) */
  function move(px: number, py: number): boolean {
    if (!sw) return false;
    const dx = px - sw.x0, dy = py - sw.y0;
    if (!sw.on) {
      if (dx * dx + dy * dy < 100) return false;
      // on the map more sideways than up or down is a floor (a natural swipe runs a bit diagonal); up or down, nothing:
      // zoomed out the plan has nowhere to go. Along the rail only a clear drag
      if (Math.abs(dx) <= Math.abs(dy) * (sw.rail ? 2 : 1)) { sw = null; return false; }
      // Read once before changing styles: reading the knob after every update forced layout during the drag.
      sw.span = sw.rail ? host.knobWidth() : host.stageWidth() / 2;
      sw.on = true; host.setDragging(true);
    }
    const now = performance.now();
    sw.hist.push([now, dx]);
    while (sw.hist.length > 2 && now - sw.hist[0][0] > 90) sw.hist.shift();
    const last = host.floors().length - 1, first = host.first();
    // on the rail the knob stays under the finger; on the map a half screen's swipe is one floor, the other way
    let p = sw.rail ? sw.k0 + dx / sw.span : sw.k0 - Math.max(-1, Math.min(1, dx / sw.span));
    if (p < first) p = first - (1 - 1 / (1 + (first - p) * 0.6)); else if (p > last) p = last + (1 - 1 / (1 + (p - last) * 0.6)); // a rubber band at the ends
    sw.p = p;
    // Keep every velocity sample, but publish only the latest position once per displayed frame.
    if (!raf) raf = requestAnimationFrame(paint);
    return true;
  }
  /** the finger let go (or a second came): to the nearest floor, a flick carrying it one further */
  function end(cancel = false) {
    cancelAnimationFrame(raf); raf = 0;
    const z = sw; sw = null;
    if (!z?.on) return;
    host.setDragging(false);
    const h = z.hist, floors = host.floors(), last = floors.length - 1, first = host.first(), kp = z.p;
    const vx = h.length > 1 ? (h[h.length - 1][1] - h[0][1]) / Math.max(16, h[h.length - 1][0] - h[0][0]) : 0;
    const fling = Math.abs(vx) > 0.4 ? Math.sign(vx) * (z.rail ? 0.4 : -0.6) : 0;
    const step = Math.round(kp + fling) - z.k0, far = Math.abs(kp - z.k0) > 0.5 || fling !== 0;
    const i = cancel ? z.k0 : Math.max(first, Math.min(last, z.rail ? z.k0 + step : far ? z.k0 + Math.sign(kp + fling - z.k0) : z.k0)); // the map: one floor a swipe
    if (i === z.k0) { if (!cancel && (kp < first - 0.15 || kp > last + 0.15)) haptic.rigid(); host.setKp(i); host.settle(); return; }
    host.goTo(floors[i]);
  }
  return { start, move, end };
}

/** the rail's own listeners (an action): a drag along it, or a tap on a floor (a drag's let-go isn't a tap, swiped()).
 *  Listeners in code: the rail stays a plain tablist for the screen reader. `off`: no dragging (on the way) */
export function railGestures(s: FloorSwipe, off: () => boolean) {
  let swiped = false;
  const down = (e: PointerEvent) => { if (off()) return; swiped = false; s.start(e.clientX, e.clientY, true); };
  function move(e: PointerEvent) {
    if (!s.move(e.clientX, e.clientY)) return;
    // held only once it's a drag: captured from the start, a tap's click would go to the rail, not the floor's button
    if (!swiped) (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    swiped = true;
  }
  const up = () => s.end();
  function swipeable(el: HTMLElement) {
    const on = [['pointerdown', down], ['pointermove', move], ['pointerup', up], ['pointercancel', up]] as const;
    on.forEach(([k, f]) => el.addEventListener(k, f as EventListener, { passive: true }));
    return { destroy() { on.forEach(([k, f]) => el.removeEventListener(k, f as EventListener)); s.end(true); } };
  }
  return { swipeable, swiped: () => swiped };
}

/** the floor changing as a lift does: going up (up > 0) the floor you leave (`was`: a still picture of it as it stood,
 *  words and marks too) sinks below you, smaller and lower, and the next one comes down from above, nearer, settling to
 *  size; going down, the other way round. Pure numbers (floorSwipe.test.ts): every part scales about the screen's middle
 *  (x, y on the stage) and travels the same height, so the picture, the words and the marks stay one; each ends exactly
 *  where it stands (no jump at the end). `k`: the floor picture's own scale (its moves are in its own units). Reduced
 *  motion, power saving: a short fade, nothing moves */
export function liftFrames(up: number, quiet: boolean, x: number, y: number, h: number, k = 1) {
  const near = 1.3, far = 0.78, rise = 0.14 * h; // a storey's depth: the owner did not notice 1.08 / 0.93 without travel
  const s0 = quiet ? 1 : up > 0 ? near : far, s1 = quiet ? 1 : up > 0 ? far : near;
  const d0 = quiet ? 0 : up > 0 ? -rise : rise; // the new floor starts above (going up) or below
  const t = (dy: number, s: number, u = 1) => `translate(0px, ${dy / u}px) scale(${s})`;
  const come = [0, 1].map((i) => ({ transform: t(d0 * (1 - i), s0 + (1 - s0) * i), offset: i }));
  return {
    timing: { duration: quiet ? motion().fast : 720, easing: quiet ? 'ease-out' : 'cubic-bezier(.45, .05, .2, 1)', fill: 'both' } as const,
    // the floor left: gone by a little past the middle, so the one coming is never under a ghost
    leave: [{ transform: t(0, 1), opacity: 1, offset: 0 }, { opacity: 0, offset: quiet ? 1 : 0.6 }, { transform: t(-d0, s1), opacity: 0, offset: 1 }],
    come: come.map((f, i) => ({ ...f, opacity: [0, 1][i] })),
    img: [0, 1].map((i) => ({ transform: t(d0 * (1 - i), s0 + (1 - s0) * i, k), opacity: i, offset: i })),
    // the marks are placed by the camera's transform: the same move for them is `scale` and `translate` beside it
    marks: [0, 1].map((i) => { const s = s0 + (1 - s0) * i; return { scale: `${s}`, translate: `${(1 - s) * x}px ${(1 - s) * y + d0 * (1 - i)}px`, opacity: i, offset: i }; }),
  };
}

/** the lift (liftFrames) on the map's parts. Gives the moves, the leaving one first, for the map to let go together (CampusMap's turn) */
export function liftFloor(first: HTMLElement, was: HTMLElement, canvas: HTMLElement, plan: HTMLElement, up: number, x: number, y: number, h: number): Animation[] {
  const fresh = first.querySelector<HTMLImageElement>('img:not(.q)'), m = new DOMMatrix(getComputedStyle(first).transform);
  const f = liftFrames(up, calm(), x, y, h, m.a);
  if (fresh) fresh.style.transformOrigin = `${(x - m.e) / m.a}px ${(y - m.f) / m.a}px`;
  return [
    was.animate(f.leave, f.timing),
    canvas.animate(f.come, f.timing),
    plan.animate(f.marks, f.timing),
    ...(fresh ? [fresh.animate(f.img, f.timing)] : []),
  ];
}

/** the floors next to this one decoded ahead (each one's overview: its coarsest tile), so the new one is there the
 *  moment the floor changes. Overlapping neighbours are reused instead of created and decoded again; only this floor
 *  and its neighbours are kept (at most three 512px sheets) */
export function decodeAhead(kept: Map<string, HTMLImageElement>, urls: string[]): void {
  for (const url of kept.keys()) if (!urls.includes(url)) kept.delete(url);
  for (const url of urls) if (!kept.has(url)) {
    const im = new Image(); im.src = url; void im.decode().catch(() => {}); kept.set(url, im);
  }
}
