// What MapLibre draws for the campus map (CampusMap.svelte): the floor's tiles, the labels, the pins' places. Plain
// builders of MapLibre's sources, layers and paint, from the map's frame and look; CampusMap gives them to
// the map and gives them again when one of those changes.
import { Map as GLMap, type GeoJSONSource, type MapMouseEvent, type LayerSpecification, type LngLat, type SourceSpecification, type StyleSpecification } from 'maplibre-gl';
import { Z0, LEVELS, NUM, NUM_W, NUM_TIER, STEPS, lngLat, zoomFor, widthAt, tilesOf, tileSize, type Frame } from '../../lib/mapgl';

/** the floor's tiles, inside the plan's bounds */
function planSource(fr: Frame, dark: boolean, floor: number): SourceSpecification {
  const [w, n] = lngLat(fr, 0, 0), [e, s] = lngLat(fr, 1, 1);
  return { type: 'raster', tiles: [tilesOf(dark, floor)], tileSize: tileSize(devicePixelRatio || 1), minzoom: Z0, maxzoom: Z0 + LEVELS, bounds: [w, s, e, n] };
}
const planLayer: LayerSpecification = { id: 'plan', type: 'raster', source: 'plan', paint: { 'raster-fade-duration': 300 } };

/** the labels: one layer a tier (always; from mid zoom; up close: far off the small ones were specks).
 *  Each is printed on the plan: its size (lib/mapgl.ts, in units of a 1000-wide plan) grows with the
 *  plan, and it fades in as it gets big enough to read */
const ZS = [-1, 0, 1, 2, 3, 4].map((n) => Z0 + n);
// a number never leaves its room's walls and never swells into a giant: the plan's own size (fitted to
// the room, lib/mapgl.ts) up to a reading size and no further; one too small to read yet waits for the pinch
// (a zone's name, tier 3, is the one that grows with the plan unbounded: it spans its block)
const at = (p: number) => ['min', ['case', ['==', ['get', 'tier'], 3], 999, ['<=', ['get', 'rank'], 1], 17, 14], ['*', ['get', 's'], p / 1000]];
const px = (fr: Frame, z: number) => at(widthAt(fr, z));
// the size by two stops round every zoom the map goes to: MapLibre sizes a label between the stops round its tile's
// zoom and holds it past them, so stops a zoom apart froze labels of a tile kept from another zoom at a wrong size.
// Between two stops `exponential 2` is a straight line in the plan's width on screen: it is drawn through the size
// wanted on the opening view (a plan HOME px wide) and at 4x (FAR px), and held from there on. (Stops far out and far
// in, as before, drew that line through the cap's corner: every number stayed ~6 px at every zoom.)
const LO = 300, HOME = 440, FAR = 2000;
function wordSize(fr: Frame) {
  const h = at(HOME), f = at(FAR);
  return ['interpolate', ['exponential', 2], ['zoom'], zoomFor(fr, LO), ['max', 0.5, ['-', h, ['*', (HOME - LO) / (FAR - HOME), ['-', f, h]]]], zoomFor(fr, FAR), f];
}
function wordFade(fr: Frame) {
  // gone under 6 px, whole from 8 px (blended between the stops)
  const seen = (z: number) => ['*', ['get', 'alpha'], ['max', 0, ['min', 1, ['/', ['-', px(fr, z), 6], 2]]]];
  return { 'text-opacity': ['interpolate', ['linear'], ['zoom'], ...ZS.flatMap((z) => [z, seen(z)])] };
}
/** a zone's name: on its block at every zoom (no numbers under it to give way to) */
const fadeOf = (fr: Frame, tier: number) => (tier === 3 ? { 'text-opacity': ['get', 'alpha'] } : wordFade(fr));
const TIERS = [3, 0, 1, 2]; // a zone's name under the rest, in no one's way
// what every label layer shares; the font's first name is the weight, the second the family: the glyphs are drawn from the page's own fonts
const layout = (weight: string) => ({
  'text-field': ['get', 't'], 'text-font': [`Inter Variable ${weight}`, 'Inter Variable'], 'text-rotate': ['get', 'turn'], 'text-anchor': ['case', ['get', 'left'], 'left', 'center'],
  'text-line-height': 1.1, 'text-letter-spacing': ['get', 'space'], 'text-max-width': 60, 'symbol-sort-key': ['get', 'rank'],
});
const paint = { 'text-color': ['get', 'color'], 'text-halo-color': ['case', ['==', ['get', 'halo'], ''], 'rgba(0,0,0,0)', ['to-color', ['get', 'halo']]], 'text-halo-width': 1.3 };
function wordLayers(f: Frame): LayerSpecification[] {
  const words = (tier: number) => ({
    id: `words${tier}`, type: 'symbol', source: 'words', filter: ['==', ['get', 'tier'], tier], minzoom: tier === 1 ? zoomFor(f, 700) : tier === 2 ? zoomFor(f, 1100) : 0,
    layout: {
      ...(tier === 3 ? { 'text-allow-overlap': true, 'text-ignore-placement': true } : {}),
      ...layout('Semibold'), 'text-size': wordSize(f), 'text-padding': 1,
    },
    paint: { ...paint, ...fadeOf(f, tier) },
  });
  // the room numbers: a layer a step, each there from the plan's width its
  // numbers fit their rooms at (lib/mapgl.ts stepOf), so none crosses a wall and none waits unseen in a neighbour's
  // way; one size for all, by two stops as the words'. Under the names, the ones seen from further out first
  const nums = STEPS.map((w, i) => {
    const minzoom = zoomFor(f, w);
    return {
      id: `nums${i}`, type: 'symbol', source: 'words', filter: ['==', ['get', 'tier'], NUM_TIER + i], minzoom,
      layout: { ...layout('Medium'), 'text-size': ['interpolate', ['exponential', 2], ['zoom'], zoomFor(f, NUM_W[0]), NUM[0], zoomFor(f, NUM_W[1]), NUM[1]], 'text-padding': 2 },
      // Reach zero before the layer stops drawing on zoom-out. Below minzoom it cannot reserve collision space.
      paint: i === 0 ? paint : { ...paint, 'text-opacity': ['interpolate', ['linear'], ['zoom'], minzoom, 0, zoomFor(f, w * 1.02), 1] },
    };
  }).reverse();
  // a staff zone's block, sunk under its name
  const shut = { id: 'shut', type: 'fill', source: 'words', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': ['to-color', ['get', 'fill']], 'fill-opacity': 0.58, 'fill-antialias': false } };
  return [shut, words(3), ...nums, ...TIERS.slice(1).map(words)] as unknown as LayerSpecification[];
}

/** my flaws' pins win over the labels: each holds its place among them as an empty mark, so a label
 *  under a pin gives way */
export const pinData = (fr: Frame, pts: { u: number; v: number }[]) => ({ type: 'FeatureCollection' as const, features: pts
  .map(({ u, v }) => ({ type: 'Feature' as const, properties: {}, geometry: { type: 'Point' as const, coordinates: lngLat(fr, u, v) } })) });
const pinLayer = { id: 'pins', type: 'symbol', source: 'pins', layout: { 'icon-image': 'pin', 'icon-allow-overlap': true } } as LayerSpecification;

/** A found room on our map: its whole floor lit, not a ring on its number (every hall of a place with several: the
 *  three libraries). Three looks while the owner picks one, ?found=spot|ink: glow (the default): the floor washed in
 *  the accent, a crisp edge and a soft light round it; spot: the rest of the floor dimmed, the room as it is under a
 *  bright edge; ink: the app's black and white, no colour. Drawn by MapLibre under the labels: nothing of it is in
 *  the DOM or moves on a timer, so it costs a phone nothing */
type FoundLook = 'glow' | 'spot' | 'ink';
const foundLook = (): FoundLook => (['spot', 'ink'] as const).find((v) => v === new URLSearchParams(location.search).get('found')) ?? 'glow';
/** the name printed in a lit room: bright on its light */
export const foundInk = (dark: boolean) => (dark ? '#ffffff' : foundLook() === 'glow' ? '#16296b' : '#0b1020');
/** areas: outlines [u, v, u, v, ...] (lib/mapgl.ts areasOf) */
export function foundData(fr: Frame, areas: number[][], dark: boolean, accent: string) {
  accent ||= '#3B6BFF';
  const d = dark ? 1 : 0, mono = dark ? '#ffffff' : '#0b1020', FOUND = foundLook();
  const [ink, edge, wash, glow] = FOUND === 'glow' ? [accent, dark ? '#8fa8ff' : accent, [0.2, 0.36][d], [0.3, 0.5][d]]
    : FOUND === 'spot' ? [accent, dark ? '#ffffff' : accent, [0.1, 0.14][d], 0] : [mono, mono, [0.1, 0.16][d], 0];
  const ring = (l: number[]) => [...l.keys()].filter((i) => i % 2 === 0).concat(0).map((i) => lngLat(fr, l[i], l[i + 1]));
  const shape = (properties: Record<string, unknown>, coordinates: number[][][]) => ({ type: 'Feature' as const, properties, geometry: { type: 'Polygon' as const, coordinates } });
  return { type: 'FeatureCollection' as const, features: [
    // spot: everything but the rooms sinks towards the ground round the building (far past the sheet's edges)
    ...(FOUND === 'spot' && areas.length ? [shape({ rest: true, ink: dark ? '#05060a' : '#dce0ea', wash: [0.6, 0.62][d] }, [ring([-9, -9, 10, -9, 10, 10, -9, 10]), ...areas.map(ring)])] : []),
    ...areas.map((l) => shape({ rest: false, ink, edge, wash, glow }, [ring(l)])),
  ] };
}
const foundLayers = [
  { id: 'foundFill', type: 'fill', source: 'found', paint: { 'fill-color': ['get', 'ink'], 'fill-opacity': ['get', 'wash'], 'fill-antialias': false } },
  { id: 'foundGlow', type: 'line', source: 'found', filter: ['!', ['get', 'rest']], layout: { 'line-join': 'round' }, paint: { 'line-color': ['get', 'ink'], 'line-opacity': ['get', 'glow'], 'line-width': 12, 'line-blur': 10 } },
  { id: 'foundEdge', type: 'line', source: 'found', filter: ['!', ['get', 'rest']], layout: { 'line-join': 'round' }, paint: { 'line-color': ['get', 'edge'], 'line-width': 2 } },
] as unknown as LayerSpecification[];

/** what the map should show now; `wk` keys the labels' data */
type Want = { cur: number; dark: boolean; fr: Frame; wk: string; words: () => Parameters<GeoJSONSource['setData']>[0] };

/** the state the map was last given; whatever changed since (the floor, the look, the language) is given again: the
 *  source anew for other tiles, the labels' data */
export function styleSync(map: () => GLMap) {
  let planKey = '', wordsKey = '';
  const keyOf = (w: Pick<Want, 'cur' | 'dark'>) => `${w.cur}|${w.dark}`;
  /** the map was just made from this state */
  function seed(w: Pick<Want, 'cur' | 'dark' | 'wk'>) { planKey = keyOf(w); wordsKey = w.wk; }
  function sync(w: Want) {
    const m = map(), pk = keyOf(w);
    if (pk !== planKey) { planKey = pk; m.removeLayer('plan'); m.removeSource('plan'); m.addSource('plan', planSource(w.fr, w.dark, w.cur)); m.addLayer(planLayer, 'shut'); }
    if (w.wk !== wordsKey) { wordsKey = w.wk; (m.getSource('words') as GeoJSONSource).setData(w.words()); }
  }
  return { seed, sync };
}

/** the map itself, made from the state it opens in: MapLibre with only what the campus map uses (no rotation, pitch,
 *  keyboard or box zoom; the double tap is ours), the plan, the labels and the pins' places as its style */
export function makeMap(o: {
  container: HTMLElement; view: { center: LngLat | [number, number]; zoom: number }; constrain: (at: LngLat, zoom: number) => { center: LngLat; zoom: number };
  fr: Frame; dark: boolean; cur: number; words: Parameters<GeoJSONSource['setData']>[0]; pins: ReturnType<typeof pinData>; found: ReturnType<typeof foundData>;
}): GLMap {
  const [shut, ...words] = wordLayers(o.fr); // the found room's light: over a staff zone's block, under every word
  const map = new GLMap({
    container: o.container, ...o.view, attributionControl: false, renderWorldCopies: false, fadeDuration: 250,
    dragRotate: false, pitchWithRotate: false, touchPitch: false, keyboard: false, boxZoom: false, doubleClickZoom: false,
    pixelRatio: Math.min(3, devicePixelRatio || 1), transformConstrain: o.constrain,
    // tiles out of view kept for two zoom levels' worth of screens, not MapLibre's five: each is a 512 px texture
    // (~1.4 MB with its mipmaps), and at 3x a phone screen takes 15, so five levels held ~75 (~100 MB) off screen.
    // One scrolled back to comes from the browser's cache under its coarser parent, as on the first visit
    maxTileCacheZoomLevels: 2,
    validateStyle: false, // the style is ours: checking it took ~80 ms of the start at 4x CPU
    style: { version: 8, sources: { plan: planSource(o.fr, o.dark, o.cur), words: { type: 'geojson', data: o.words }, pins: { type: 'geojson', data: o.pins }, found: { type: 'geojson', data: o.found } }, layers: [planLayer, shut, ...foundLayers, ...words, pinLayer] } as StyleSpecification,
  });
  map.touchZoomRotate.disableRotation();
  map.once('style.load', () => {
    map.addImage('pin', { width: 24, height: 24, data: new Uint8Array(24 * 24 * 4) }); // a pin's place, drawn by the overlay
  });
  return map;
}

/** what the map does on MapLibre's events: the plan and the overview follow its final camera once a render frame (it can
 *  emit several camera events before a paint), the overview is a layer of its own while it moves, a finger's let-go
 *  settles the camera, taps, ready once loaded, and the QA scripts' "tap to plan" time (the first frame with the
 *  floor's tiles in it; the overview is there from frame one) */
export function wireMap(map: GLMap, o: { first: HTMLElement; follow: () => void; rest: () => void; tap: (e: MapMouseEvent) => void; ready: () => void }) {
  let followQueued = false;
  const queueFollow = () => { followQueued = true; };
  map.on('move', queueFollow); map.on('resize', queueFollow);
  map.on('render', () => { if (followQueued) { followQueued = false; o.follow(); } });
  map.on('movestart', () => { o.first.style.willChange = 'transform'; });
  map.on('moveend', () => { o.first.style.removeProperty('will-change'); });
  map.on('moveend', (e) => { if ((e as { originalEvent?: Event }).originalEvent) o.rest(); });
  map.on('click', o.tap);
  map.once('load', o.ready);
  const drawn = () => { if (map.areTilesLoaded()) { map.off('render', drawn); performance.mark('map-drawn'); } };
  map.on('render', drawn);
}
