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

/** the floor changing: the building stands still and only its floors change, as sheets in depth. Going up, the new floor
 *  settles onto the old one from a hair nearer (`was`, a still picture of the floor left with its words and marks, dims
 *  and clears over it); going down, the top sheet lifts off and clears, the floor below already in its place. Nothing
 *  travels or slides (owner, Dec 30: "the building itself stays static"). Pure numbers (floorSwipe.test.ts): every part
 *  scales about the screen's middle (x, y on the stage), so the picture, the words and the marks stay one. Reduced
 *  motion, power saving: a short fade */
export function liftFrames(up: number, quiet: boolean, x: number, y: number, dark = false) {
  const rise = up > 0, near = quiet ? 1 : 1.05;
  const out = 'cubic-bezier(.215, .61, .355, 1)', both = 'cubic-bezier(.645, .045, .355, 1)'; // cubic out; cubic in and out
  const from = rise ? near : 1; // going down the new floor is there already
  return {
    timing: { duration: quiet ? motion().fast : 450, fill: 'both' } as const,
    leave: rise ? [{ opacity: 1, offset: 0 }, { opacity: 0, offset: quiet ? 1 : 0.625 }, { opacity: 0, offset: 1 }]
      : [{ opacity: 1, transform: 'scale(1)', easing: both }, { opacity: 0, transform: `scale(${near})` }],
    dim: [{ opacity: 1, easing: out }, { opacity: rise && !quiet ? (dark ? 0.65 : 0.88) : 1 }], // over .was's black
    come: [{ transform: `scale(${from})`, easing: out }, { transform: 'scale(1)' }],
    // the marks are placed by the camera's transform: the same move for them is `scale` and `translate` beside it
    marks: [{ scale: `${from}`, translate: `${(1 - from) * x}px ${(1 - from) * y}px`, opacity: 0, easing: out }, { scale: '1', translate: '0px 0px', opacity: 1 }],
  };
}

/** the change (liftFrames) on the map's parts. Gives the moves, the leaving one first, for the map to let go together (CampusMap's turn) */
export function liftFloor(first: HTMLElement, was: HTMLElement, canvas: HTMLElement, plan: HTMLElement, up: number, x: number, y: number, dark: boolean): Animation[] {
  const fresh = first.querySelector<HTMLImageElement>('img:not(.q)'), m = new DOMMatrix(getComputedStyle(first).transform);
  const f = liftFrames(up, calm(), x, y, dark);
  if (fresh) fresh.style.transformOrigin = `${(x - m.e) / m.a}px ${(y - m.f) / m.a}px`;
  return [
    was.animate(f.leave, f.timing),
    was.firstElementChild!.animate(f.dim, f.timing),
    canvas.animate(f.come, f.timing),
    plan.animate(f.marks, f.timing),
    ...(fresh ? [fresh.animate(f.come, f.timing)] : []),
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
