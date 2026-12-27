// The map's other versions (CampusMap's menu): Uni-Q's plans and our redraw of the 2023 plans. Their words load
// with this module, only once someone turns to one of them, so our map's own chunk carries nothing of theirs.
// versions.json: the 2023 redraw's labels and boxes (tools/map before #1008), and Uni-Q's room numbers where its plan
// prints them, with the box each is fitted to.
import data from '../../assets/map/versions.json';
import { INK, labelsOf, rankOf, roomAt, sized, type Box, type Drawn, type Label, type Row, type Ver } from '../../lib/mapgl';

const V = data as unknown as {
  labels: Record<string, Row[]>; boxes: { old: Record<string, Box[]>; main: Record<string, Record<string, Box[]>> };
  rooms: Record<string, number[][]>[];
};
const PAPER: [string, string] = ['#ffffff', '#000000'];
const OLD: Drawn = { rows: V.labels, boxes: V.boxes.old, paper: PAPER };

/** a floor's labels on map `ver` (not ours: lib/mapgl.ts labelsOf). Uni-Q's: its numbers alone, each on a plate of the
 *  paper's colour over the tiny printed one, as big as the number's own box lets it */
export function labelsOn(ver: Exclude<Ver, 'kbtu'>, floor: number, dark: boolean, word: (key: string) => string, sought = ''): Label[] {
  if (ver === 'old') return labelsOf(floor, dark, word, sought, OLD);
  const d = dark ? 1 : 0;
  return Object.entries(V.rooms[floor] ?? {}).flatMap(([room, at]) => at.map(([u, v], i) => {
    const [s, t] = sized(room, V.boxes.main[floor]?.[room]?.[i], 16, false, 0, true);
    return { u, v, t, s, turn: 0, left: false, tier: 0, color: INK[d], halo: PAPER[d], space: 0, alpha: 1, rank: room === sought ? -1 : rankOf(room), plate: true };
  }));
}

/** where a room's number stands on a floor of map `ver`: [[u, v]] (none: that plan doesn't number it) */
export const roomOn = (ver: Exclude<Ver, 'kbtu'>, floor: number, room: string): number[][] =>
  ver === 'main' ? V.rooms[floor]?.[room] ?? [] : roomAt(floor, room, OLD.rows);

/** Uni-Q's numbers by floor, where its plan prints them ("free now" tints them there) */
export const uniqRooms = V.rooms;
