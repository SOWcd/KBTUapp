// The campus map's camera (CampusMap.svelte). The camera is MapLibre's (our own pan and zoom "perceived gestures
// badly"): it draws the floor's tiles of the level the size on screen needs, a finer level fading in over the coarser
// one, and the labels, which fade in and out as they find room. Here the scale is 1 when our map is as wide as the
// stage, up to MAX, and the other maps at the same scale draw the building the same size (planUnits.ts), so turning from
// one map to another moves nothing; a place on a plan is (u, v), fractions of its width and height (lib/mapgl.ts turns those into
// MapLibre's own). Plain functions over what the host hands in, read at the moment of each call.
import { LngLat, type Map as GLMap } from 'maplibre-gl';
import { lngLat, uvOf, zoomFor, widthAt, type Frame, type Ver } from '../../lib/mapgl';
import { UNITS, across } from './planUnits';

export const MAX = 8;
// off at once, settles without a crawl: a critically damped spring (an easy ease is too slow, an
// ease-out one crawls at the end)
export const spring = (p: number) => (p >= 1 ? 1 : 1 - (1 + 10 * p) * Math.exp(-10 * p));
/** zoomed out: the whole floor, where one finger turns floors and never pans (the swipe "doesn't
 *  understand what I want"); a hair of zoom left by a pinch still counts, and the let-go takes it back (rest) */
const NEAR = 1.15;

type CameraHost = {
  map: () => GLMap; fr: () => Frame; ver: () => Ver;
  panel: () => HTMLElement; stage: () => HTMLElement; side: () => HTMLElement; plan: () => HTMLElement; first: () => HTMLElement;
  /** fingers on the stage now */
  fingers: () => number;
};

export function camera(h: CameraHost) {
  const W = () => h.stage().clientWidth, H = () => h.stage().clientHeight;
  /** the shown plan's sheet to ours */
  const sheet = () => UNITS[h.ver()] / UNITS.kbtu;
  const scale = () => widthAt(h.fr(), h.map().getZoom()) / W() / sheet();
  /** the camera that shows the plan at scale k with its (u, v) at the stage's (sx, sy) */
  function cam(k: number, u: number, v: number, sx = W() / 2, sy = H() / 2) {
    const fr = h.fr(), pw = W() * k * sheet();
    return { center: lngLat(fr, u + (W() / 2 - sx) / pw, v + (H() / 2 - sy) / (pw * fr.ar)), zoom: zoomFor(fr, pw) };
  }
  /** the plan's point under a point of the stage */
  function uvAt(px: number, py: number): [number, number] { const at = h.map().unproject([px, py]); return uvOf(h.fr(), at.lng, at.lat); }
  /** the screen's middle stays on the plan, so half a screen of room past each edge: a corner, or a route under the
   *  card, can be dragged to the middle; never smaller than scale 1, never past MAX. The edges are our map's on every map */
  function within(at: LngLat, zoom: number) {
    const fr = h.fr(), ver = h.ver(), on = (n: number) => Math.min(1, Math.max(0, n)), w = W() * sheet();
    const [u, v] = across(ver, 'kbtu', ...uvOf(fr, at.lng, at.lat));
    return { center: new LngLat(...lngLat(fr, ...across('kbtu', ver, on(u), on(v)))), zoom: Math.min(zoomFor(fr, w * MAX), Math.max(zoomFor(fr, w), zoom)) };
  }
  /** what stands on the plan follows the camera: the overlay as wide as the plan is on screen (its pins keep their
   *  size), the overview under the canvas by a transform alone */
  function follow() {
    const fr = h.fr(), map = h.map(), p = map.project(lngLat(fr, 0, 0));
    lay(p.x, p.y, widthAt(fr, map.getZoom()));
  }
  function lay(x: number, y: number, pw: number) {
    const plan = h.plan();
    plan.style.width = `${pw}px`; plan.style.transform = `translate3d(${x}px,${y}px,0)`;
    h.first().style.transform = `translate3d(${x}px,${y}px,0) scale(${pw / h.fr().fx / 512})`;
  }
  /** the same for the opening view, before MapLibre is there to ask */
  function followHome() {
    const fr = h.fr(), { center: [lng, lat], zoom } = middle(), [u, v] = uvOf(fr, lng, lat), pw = widthAt(fr, zoom);
    lay(W() / 2 - u * pw, H() / 2 - v * pw * fr.ar, pw);
  }
  // The stage runs under the header; the plan rests below the floors and menu row (.side).
  const head = () => { const s = h.side(); return s.offsetTop + s.offsetHeight + 8; };
  /** the view a floor opens in: the building fills the width, not far away with bands round it (owner, Dec 5). It
   *  spans .08-.92 of our square */
  const homeK = () => 1.15;
  /** the building in the middle of what's under the header, at scale k: where the plan rests zoomed out */
  const middle = (k = homeK()) => {
    const dock = h.panel().querySelector<HTMLElement>('.dock');
    const bottom = dock ? H() - dock.offsetTop + 16 : 0;
    return cam(k, ...across('kbtu', h.ver(), 0.5, 0.5), W() / 2, head() + (H() - head() - bottom) / 2);
  };
  const out = () => scale() < homeK() * NEAR;
  /** a running glide stops where it is on screen (a finger, a floor, another version came) */
  const halt = () => h.map().stop();
  /** a glide to the whole floor: a finger in the middle of it lands it at once (it was halfway, neither out nor in) */
  let fitting = false;
  function easeFit(to: { center: LngLat | [number, number]; zoom: number }, duration: number) {
    const map = h.map();
    fitting = true; map.once('moveend', () => (fitting = false));
    map.easeTo({ ...to, duration, easing: spring });
  }
  /** a finger came: a glide to the whole floor lands at once, any other glide stops where it is */
  function grab(primary: boolean) {
    if (fitting && primary) { fitting = false; h.map().jumpTo(middle(Math.min(scale(), homeK()))); } else halt();
  }
  /** fingers let the plan go: zoomed out it may rest only in the middle and goes back there, at the size they left it
   *  under the whole floor's, or at the whole floor's from a hair over it; zoomed in it stays where it was left */
  function rest() {
    if (h.fingers() || !out()) return;
    const map = h.map(), to = middle(Math.min(scale(), homeK())), a = map.project(to.center), b = map.project(map.getCenter());
    if (Math.hypot(a.x - b.x, a.y - b.y) > 0.5 || Math.abs(to.zoom - map.getZoom()) > 0.005) easeFit(to, 380);
  }
  /** the stage's part nothing covers: above the bottom card or sheet (data-cover); measured, so the card's height and
   *  the safe areas count. One place for every framing */
  function free() {
    // offsets, not rects: a card still rising (a transform) would measure short
    const panel = h.panel(), H = panel.clientHeight; let bottom = 0;
    panel.querySelectorAll<HTMLElement>('[data-cover]').forEach((el) => {
      // a card on its way to another height (a route's step) counts as tall as it will stand
      let grow = 0;
      for (const a of el.getAnimations({ subtree: true })) {
        const fx = a.effect;
        if (a instanceof CSSTransition && a.transitionProperty === 'height' && fx instanceof KeyframeEffect && fx.target)
          grow += parseFloat(String(fx.getKeyframes()[1]?.height)) - parseFloat(getComputedStyle(fx.target).height) || 0;
      }
      bottom = Math.max(bottom, H - el.offsetTop + grow);
    });
    return { top: head() + 16, bottom: bottom ? bottom + 12 : 0 }; // under the header's row
  }
  /** where to glide to show all of `pts`, between the buttons at the top and the card at the bottom: the whole
   *  step, never closer than it fits (the way didn't fit and he had to find himself) */
  function fitOf(pts: number[][]) {
    const { top, bottom } = free(), us = pts.map((p) => p[0]), vs = pts.map((p) => p[1]), W = h.stage().clientWidth, H = h.stage().clientHeight - top - bottom;
    const bw = Math.max(...us) - Math.min(...us) + 0.08, bh = (Math.max(...vs) - Math.min(...vs)) * h.fr().ar + 0.08;
    return { u: (Math.min(...us) + Math.max(...us)) / 2, v: (Math.min(...vs) + Math.max(...vs)) / 2, zoom: Math.min(3.2, Math.max(1, Math.min(1 / bw, H / (bh * W)) / sheet())) };
  }
  return { W, H, scale, cam, uvAt, within, follow, followHome, head, middle, out, halt, easeFit, grab, rest, free, fitOf };
}
