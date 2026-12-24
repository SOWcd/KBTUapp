// Floor previews and navigation for CampusMap; gestures and lift animations live in floorSwipe.ts.
import { tick, untrack } from 'svelte';
import { FLOORS, HAS, overview, tilesOf as tilesAt, VERS, Z0 as SHEET_Z, type Ver } from '../../lib/mapgl';
import { theme } from '../../lib/state/theme.svelte';
import { haptic } from '../../lib/tg';
import { jelly } from '../../ui/glass';
import { floorSwipe, railGestures, liftFloor, decodeAhead } from './floorSwipe';
import { setWorkerUrl, prewarm } from 'maplibre-gl';
// MapLibre's worker as a file of ours (it looks for one next to itself, which a bundle doesn't have); through the
// build, so its syntax is lowered for old iOS like the rest
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
setWorkerUrl(workerUrl);
const warmed: HTMLImageElement[] = [];
/** the first floor in four tiles, twice as sharp as its overview: each one's place [x, y] and picture */
export const quarters = (dark: boolean) => [[0, 0], [1, 0], [0, 1], [1, 1]].map(([x, y]) =>
  ({ x, y, src: tilesAt(dark, 1).replace('{z}', String(SHEET_Z + 1)).replace('{x}_{y}', `${2 ** SHEET_Z + x}_${2 ** SHEET_Z + y}`) }));
/** Ahead of the first tap (lib/map.ts warmMap, in an idle moment after the app starts, so the first tap
 *  opens the map at once): MapLibre's workers started, the floor the map opens on by default decoded as its overview,
 *  its first tiles in the browser's cache, in the app's theme (the other one's overview comes once the map is up). This chunk itself is loaded by whoever calls this */
export function warm(): void {
  if (warmed.length) return;
  prewarm();
  const dark = theme.current === 'dark';
  const im = new Image(); im.src = overview(dark, 1); void im.decode().catch(() => {}); warmed.push(im);
  for (const q of quarters(dark)) fetch(q.src).catch(() => {});
}

type FloorHost = {
  ver: () => Ver;
  cur: () => number;
  dark: () => boolean;
  onWay: () => boolean;
  /** MapLibre is up */
  ready: () => boolean;
  halt: () => void;
  pick: (floor: number) => void;
  first: () => HTMLElement;
  canvas: () => HTMLElement;
  W: () => number;
  H: () => number;
};

export function mapFloors(host: FloorHost) {
  // ---- floors: a tap on the rail, a drag along it, or a sideways swipe on the map while it's zoomed out. The floors
  // share one frame, so another floor keeps the view and only the tiles change; the knob springs over with the jelly
  // squash, follows the finger while it drags (on the map: a page turn, to the left goes a floor up), and the floor
  // changes on the let-go.
  let knob = $state<HTMLSpanElement>();
  let kp = $state(0), dragging = $state(false);
  const has = $derived(HAS[host.ver()]); // the rail keeps all six: one this map lacks is dimmed there
  const idxOf = (n: number) => FLOORS.indexOf(n);
  // the knob goes wherever the floor comes from (a tap, a search, a route step)
  $effect(() => { const i = idxOf(host.cur()); if (!untrack(() => dragging)) { kp = i; jelly(untrack(() => knob)); } });
  // the change itself: a lift's depth, the floor left sinking away or rising (floorSwipe.ts liftFloor)
  let ghost = $state<string | null>(null), ghostEl = $state<HTMLImageElement>();
  async function goTo(n: number) {
    if (n === host.cur() || !has.includes(n)) return;
    haptic.select(); host.halt();
    const up = Math.sign(idxOf(n) - idxOf(host.cur()));
    ghost = overview(host.dark(), host.cur(), host.ver()); // the floor being left, as its overview
    host.pick(n);
    await tick();
    if (!ghostEl) return;
    const src = ghost;
    liftFloor(host.first(), ghostEl, host.canvas(), up, host.W() / 2, host.H() / 2, () => { if (ghost === src) ghost = null; });
  }
  // the floors next to this one decoded ahead, and once the map is up this floor on the other maps and in the other
  // theme, so the new one is there the moment the floor, the map or its theme changes (floorSwipe.ts)
  const previews = new Map<string, HTMLImageElement>();
  $effect(() => {
    const f = host.cur(), dark = host.dark(), ver = host.ver();
    decodeAhead(previews, [...has.filter((n) => Math.abs(n - f) < 2).map((n) => overview(dark, n, ver)),
      ...(host.ready() ? [overview(!dark, f, ver), ...VERS.filter((v) => v !== ver && HAS[v].includes(f)).map((v) => overview(dark, f, v))] : [])]);
  });
  // the gestures themselves: floorSwipe.ts (the rail's listeners too: railGestures)
  const swipe = floorSwipe({
    floors: () => FLOORS, first: () => idxOf(has[0]), cur: host.cur, knobWidth: () => knob?.offsetWidth || 42, stageWidth: host.W,
    setKp: (p) => (kp = p), setDragging: (on) => (dragging = on), goTo: (n) => void goTo(n), settle: () => jelly(knob),
  });
  const { swipeable, swiped } = railGestures(swipe, host.onWay);
  return {
    swipe, swipeable, swiped, goTo, stop: () => previews.clear(),
    get floors() { return has; },
    get kp() { return kp; },
    get dragging() { return dragging; },
    get ghost() { return ghost; },
    get knob() { return knob; },
    set knob(el: HTMLSpanElement | undefined) { knob = el; },
    get ghostEl() { return ghostEl; },
    set ghostEl(el: HTMLImageElement | undefined) { ghostEl = el; },
  };
}
