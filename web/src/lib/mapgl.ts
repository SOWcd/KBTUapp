// The campus map's frame for MapLibre (a ready, fast library moves the map, not our own pan and zoom).
// No geography: every map is a square sheet, one web-mercator tile at zoom Z0 right and down of the world's middle,
// 8192 px at its finest level, cut in tiles (tools/map/tiles.mjs) under public/map/<cut>/. A plan is the sheet's top
// left part: `fx` of its width, `ar` its height to its width; a point of it is (u, v), fractions of its own width and
// height, as everywhere else in the map (rooms, routes, flaws). Nothing here needs MapLibre: the tests run it.
import labels from '../assets/map/labels.json';
import uniq from '../assets/map/uniq-tiles.json';
import uniqRooms from '../assets/map/uniq-rooms.json';
import boxes from '../assets/map/boxes.json';
import zones from '../assets/map/zones.json';
import areas from '../assets/map/areas.json';
import { SPOTS, normRoom } from './map';

export const Z0 = 6, LEVELS = 4, SHEET = 8192;
export type Ver = 'main' | 'kbtu' | 'old';
export type Frame = { fx: number; ar: number };
export const FRAMES: Record<Ver, Frame> = { main: { fx: uniq.w / SHEET, ar: uniq.h / uniq.w }, kbtu: { fx: 1, ar: 1 }, old: { fx: 1, ar: 1 } };
/** the floors each map has: Uni-Q's the basement too */
export const HAS: Record<Ver, number[]> = { main: [0, 1, 2, 3, 4, 5], kbtu: [1, 2, 3, 4, 5], old: [1, 2, 3, 4, 5] };

const K = 2 ** -Z0;
/** a plan's point as MapLibre's [lng, lat] */
export function lngLat(f: Frame, u: number, v: number): [number, number] {
  const x = 0.5 + u * f.fx * K, y = 0.5 + v * f.ar * f.fx * K;
  return [(x - 0.5) * 360, (360 / Math.PI) * Math.atan(Math.exp((0.5 - y) * 2 * Math.PI)) - 90];
}
/** and back: [u, v] */
export function uvOf(f: Frame, lng: number, lat: number): [number, number] {
  const x = lng / 360 + 0.5, y = 0.5 - Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) / (2 * Math.PI);
  return [(x - 0.5) / (f.fx * K), (y - 0.5) / (f.ar * f.fx * K)];
}
/** the zoom at which the plan is `px` CSS pixels wide, and the width at a zoom (MapLibre's world is 512 px at zoom 0) */
export const zoomFor = (f: Frame, px: number): number => Z0 + Math.log2(px / (512 * f.fx));
export const widthAt = (f: Frame, zoom: number): number => 512 * f.fx * 2 ** (zoom - Z0);

/** the tiles: public/map, next to index.html; a cut's folder (dark: our map is drawn twice) */
const MAPS = `${import.meta.env.BASE_URL}map/`;
const cutOf = (ver: Ver, dark: boolean): string => (ver === 'main' ? 'u2' : ver === 'old' ? 'o2' : dark ? 'k5d' : 'k5');
export const tilesOf = (ver: Ver, dark: boolean, floor: number): string => `${MAPS}${cutOf(ver, dark)}/f${floor}/{z}/{x}_{y}.webp`;
/** a floor's whole sheet in one small picture (its coarsest tile): what shows the moment the map opens */
export const overview = (ver: Ver, dark: boolean, floor: number): string =>
  tilesOf(ver, dark, floor).replace('{z}', String(Z0)).replace('{x}_{y}', `${2 ** (Z0 - 1)}_${2 ** (Z0 - 1)}`);
/** the 2023 plan as it was given, a picture a floor (to compare the redraw with) */
export const scan = (floor: number): string => `${MAPS}p1/f${floor}.webp`;
/** where each floor's picture lies in the redraw's frame, [left, top, right, bottom] as fractions of it: the redraw put
 *  all floors into one frame, the given pictures each have their own (fitted by the red walls' extent in both) */
export const SCAN_AT: Record<number, number[]> = {
  1: [-0.009, -0.0009, 1.0107, 1.0181], 2: [0, 0, 1, 1], 3: [0.0282, 0.0255, 0.9583, 0.9559], 4: [0.0022, -0.0012, 0.9986, 0.9954], 5: [-0.0031, -0.0045, 1.0023, 1.001],
};
/** a tile's side on screen: 512 px tiles shown small enough for the screen's density (a level may stretch 1.4 times,
 *  as the map before MapLibre let it) */
export const tileSize = (dpr: number): number => Math.round((512 * 1.4) / Math.min(3, Math.max(1, dpr)));

// ---- the words ----
type Row = [number, number, string, string, number, number, number, number, string, string, string, string, number, number];
const DRAWN = labels as unknown as Record<'old' | 'kbtu', Record<string, Row[]>>;
const ROOMS = uniqRooms as unknown as Record<string, number[][]>[];
const isRoom = (r: Row) => /^r\d/.test(r[3]) || /^\d{2,3}[a-z\u0430-\u0433]?$/i.test(r[2]); // a letter after the number, Latin or Cyrillic (as escapes)
const roomName = (r: Row) => normRoom(r[3] ? r[3].slice(1) : r[2]);
/** how big a room is drawn on our map (its number is fitted to its box): the bigger win a place among the labels */
const BIG: Record<string, number> = {};
for (const rows of Object.values(DRAWN.kbtu)) for (const r of rows) if (isRoom(r)) BIG[roomName(r)] = r[4];
const HALL = new Set(SPOTS.filter((s) => s.room).map((s) => s.room!));
const rankOf = (room: string) => (HALL.has(room) ? 0 : 20 - (BIG[room] ?? 9));

/** where a room's number stands on a floor of a map: [[u, v]] (none: the plan doesn't number it) */
export function roomAt(ver: Ver, floor: number, room: string): number[][] {
  if (ver === 'main') return ROOMS[floor]?.[room] ?? [];
  return (DRAWN[ver][floor] ?? []).filter((r) => isRoom(r) && roomName(r) === room).map((r) => [r[0], r[1]]);
}

/** A found room's whole floor on our map, as outlines [u, v, u, v, ...] (tools/map/areas.mjs): the room's own, or
 *  every hall of the named place it stands for (the library is 158, and two halls more). None: a map or a room
 *  without one, ringed on its number as before */
const AREAS = areas as unknown as Record<string, Record<string, number[][]>>;
export function areasOf(ver: Ver, floor: number, room: string): number[][] {
  const on = ver === 'kbtu' ? AREAS[floor] : undefined, place = SPOTS.find((s) => s.room === room)?.k;
  return (place && on?.[place]) || on?.[room] || [];
}
/** is a point of the plan in an outline */
export const inArea = (l: number[], u: number, v: number): boolean => {
  let odd = false;
  for (let i = 0, j = l.length - 2; i < l.length; j = i, i += 2) if ((l[i + 1] > v) !== (l[j + 1] > v) && u < l[i] + ((v - l[i + 1]) * (l[j] - l[i])) / (l[j + 1] - l[i + 1])) odd = !odd;
  return odd;
};

type Label = { u: number; v: number; t: string; s: number; turn: number; left: boolean; tier: number; color: string; halo: string; space: number; alpha: number; rank: number; plate: boolean };
const INK = ['#1c1c1e', '#e5e5ea'], PAPER = ['#ffffff', '#0d0d0d'];

// ---- a room number of our maps: one size for every room, a quiet ink, drawn only once it stands inside its room ----
/** its size on screen (px) by the plan's width (px): NUM[0] on the smallest phone's opening view (a plan NUM_W[0] wide),
 *  growing to NUM[1] at NUM_W[1] and held from there on; [light, dark] inks, AA on a room's fill and quieter than names */
export const NUM = [8, 12], NUM_W = [368, 872], NUM_INK = ['#565d72', '#b4bacb'];
/** the plan's widths at which more numbers come in, from the smallest phone's plans to the closest zooms */
export const STEPS = [320, 368, 412, 430, 448, 472, 494, 540, 600, 680, 780, 900, 1050, 1250, 1500, 1950, 3000, 3800, 5000];
export const NUM_TIER = 10; // a number's tier: NUM_TIER + its step (a layer a step: CampusMap's mapLayers.ts)
/** the step from which a number of fit size s (units of a 1000-wide plan) is no bigger than its room takes */
export function stepOf(s: number): number {
  if (s <= 0) return -1;
  const a = (1.05 * s) / 1000, k = (NUM[1] - NUM[0]) / (NUM_W[1] - NUM_W[0]); // 1.05: half of fit()'s margin
  const low = NUM[0] / a;
  if (low <= NUM_W[0]) return STEPS.findIndex((w) => w >= low);
  const rise = a > k ? (NUM[0] - k * NUM_W[0]) / (a - k) : Infinity;
  const w = rise <= NUM_W[1] ? rise : NUM[1] / a;
  return STEPS.findIndex((e) => e >= w);
}

// ---- staff-only zones: blocks shut to students (zones.json: a floor of our map, the block's box [u0, v0, u1, v1],
// its name's kmap.* key). A zone is one muted block under its big name; the numbers of the rooms in it aren't drawn
// (a search still finds them: roomAt, and the one looked for is drawn) ----
type Zone = { key: string; floor: number; box: number[] };
const zonesOn = (ver: Ver, floor: number): Zone[] => (ver === 'kbtu' ? (zones as Zone[]).filter((z) => z.floor === floor) : []);
const inBox = (b: number[], u: number, v: number) => u >= b[0] && u <= b[2] && v >= b[1] && v <= b[3];
/** the zones' blocks on a floor for the map's fill: each sinks towards the ground round the building */
export const shutOf = (ver: Ver, floor: number, dark: boolean) => zonesOn(ver, floor).map((z) => ({ box: z.box, fill: dark ? '#0a0b10' : '#dce0ea' }));

// ---- a label printed inside its own room (labels "pasted on top" ran over walls) ----
type Box = number[]; // tools/map/boxes.mjs: [l, r] free along the words for each band of half-height BANDS[i]
const BOXES = boxes as unknown as { kbtu: Record<string, Box[]>; old: Record<string, Box[]>; main: Record<string, Record<string, Box[]>> };
const BANDS = [3, 5, 8, 12, 18];
/** a text's width in em, Inter Semibold near enough (no font to measure in the tests): a margin covers the rest */
export function ems(t: string, space = 0): number {
  let w = 0;
  for (const c of t) w += /\d/.test(c) ? 0.6 : c === ' ' ? 0.27 : /[.,:;'"\u00ab\u00bb\u201c\u201d#()-]/.test(c) ? 0.32 : /[A-Z\u0410-\u042f\u0401]/.test(c) ? 0.7
    : /[\u0436\u0448\u0449\u044b\u044e\u043c\u0444mw]/.test(c) ? 0.78 : 0.57;
  return w + space * [...t].length;
}
/** the biggest size (in units of a 1000-wide plan) the words take inside their box, and the words as they stand: on
 *  one line, or two when that makes them much bigger. low: only the length counts (Uni-Q's plate covers the
 *  printed number round it). 0: they fit nowhere */
export function fit(t: string, box: Box, left: boolean, space = 0, low = false): [number, string] {
  const size = (lines: string[]) => {
    const w = Math.max(...lines.map((l) => ems(l, space))) * 1.1, half = 0.5 + 0.6 * (lines.length - 1);
    let best = 0;
    BANDS.forEach((h, i) => {
      const room = left ? box[i * 2 + 1] : 2 * Math.min(box[i * 2], box[i * 2 + 1]);
      best = Math.max(best, Math.min(low ? Infinity : h / half, room / w));
    });
    return best;
  };
  const one = size([t]), cut = t.lastIndexOf(' ', t.length / 2) + 1 || t.indexOf(' ') + 1;
  if (!cut || low) return [one, t];
  const two = [t.slice(0, cut - 1), t.slice(cut)], s2 = size(two);
  return s2 > one * 1.15 ? [s2, two.join('\n')] : [one, t];
}
/** a label's size: as big as its room lets it, never more than CAP times its print; a box that read nothing (the
 *  point on a piece of furniture) leaves the print as drawn */
const CAP = 2.5, MAXS = 30;
function sized(t: string, box: Box | undefined, print: number, left: boolean, space: number, low = false): [number, string] {
  if (!box || box.every((n) => !n)) return [print, t];
  const [s, words] = fit(t, box, left, space, low);
  return [Math.min(s, CAP * print, MAXS), words];
}

/** A floor's labels, printed on the plan: each in its own room at the biggest size the room takes,
 *  growing and shrinking with the plan as one zooms, gone while too small to read (CampusMap's layers). The collision
 *  of labels still decides between two that meet, halls and bigger rooms first. Room numbers and names always; the
 *  small print of our map (a legend, a two-line name) from mid zoom. word: a kmap.* key in the UI's language;
 *  sought: the room looked for, placed first and always drawn. On our maps a room number is one size for all rooms
 *  and comes in at the step it fits its room from (stepOf); a staff zone has its name and no numbers */
export function labelsOf(ver: Ver, floor: number, dark: boolean, word: (key: string) => string, sought = ''): Label[] {
  const d = dark ? 1 : 0, rank = (room: string) => (room === sought ? -1 : rankOf(room));
  if (ver === 'main') return Object.entries(ROOMS[floor] ?? {}).flatMap(([room, at]) => at.map(([u, v], i) => {
    const [s, t] = sized(room, BOXES.main[floor]?.[room]?.[i], 16, false, 0, true);
    return { u, v, t, s, turn: 0, left: false, tier: 0, color: INK[d], halo: PAPER[d], space: 0, alpha: 1, rank: rank(room), plate: true };
  }));
  const bx = BOXES[ver][floor] ?? [], shut = zonesOn(ver, floor);
  const names: Label[] = shut.map(({ key, box: [u0, v0, u1, v1] }) => {
    // a zone's name spans its block, along the longer side
    const t = word(key), w = (u1 - u0) * 1000, h = (v1 - v0) * 1000, tall = h > w, space = 0.3;
    return { u: (u0 + u1) / 2, v: (v0 + v1) / 2, t, s: Math.min((0.8 * Math.max(w, h)) / ems(t, space), 0.6 * Math.min(w, h)), turn: tall ? -90 : 0, left: false, tier: 3,
      color: NUM_INK[d], halo: '', space, alpha: 0.6, rank: 50, plate: false };
  });
  return [...names, ...(DRAWN[ver][floor] ?? []).flatMap((r, i): Label[] => {
    if (r[7] === 3) return []; // an area's name printed on the plan: the zones name their blocks now
    const room = isRoom(r), street = r[4] >= 30 || r[12] > 0.2, small = !room && !street && (r[4] < 9 || /^(level0|staff)$/.test(r[3]));
    const [s, t] = sized(r[3] ? word(r[3]) : r[2].replace(/ street$/i, ''), bx[i], r[4], r[6] === 1, r[12]); // a street is its name alone, as the kmap.st* words are
    const mine = room && roomName(r) === sought;
    if (room && !mine && shut.some((z) => inBox(z.box, r[0], r[1]))) return [];
    const step = room && !mine ? stepOf(s) : 0;
    if (step < 0) return [];
    return [{ u: r[0], v: r[1], t, s, turn: r[5], left: r[6] === 1, tier: room ? NUM_TIER + step : small ? Math.max(1, r[7]) : r[7],
      color: room ? NUM_INK[d] : (r[8 + d] as string) || INK[d], halo: (r[10 + d] as string) || (ver === 'old' ? PAPER[d] : ''),
      space: r[12], alpha: r[13], rank: room ? rank(roomName(r)) : street ? 40 : small ? 30 : 1, plate: false }];
  })];
}
/** the labels as GeoJSON for the map's symbol layers, and the staff zones' blocks (shutOf) for its fill */
export function labelData(f: Frame, list: Label[], shut: { box: number[]; fill: string }[] = []) {
  return { type: 'FeatureCollection' as const, features: [
    ...shut.map(({ box: [u0, v0, u1, v1], fill }) => ({ type: 'Feature' as const, properties: { fill }, geometry: { type: 'Polygon' as const, coordinates: [[[u0, v0], [u1, v0], [u1, v1], [u0, v1], [u0, v0]].map(([u, v]) => lngLat(f, u, v))] } })),
    ...list.map(({ u, v, ...p }) => ({ type: 'Feature' as const, properties: p, geometry: { type: 'Point' as const, coordinates: lngLat(f, u, v) } })),
  ] };
}
