// Two frames: our map's, and the sheet the rooms' coordinates, the named places and the routes' graph are written in
// (uniq-rooms.json, map_graph_kbtu.json: Uni-Q's plan), fitted to ours by its room numbers (median error ~9 of 1000
// units). Plan units: ours is a 1000-unit square at (120, 130) of them; a flaw's spot is kept in these.
import uniq from '../../assets/map/uniq-tiles.json';
import { roomAt } from '../../lib/mapgl';

const FIT = [[0.186469, 0.000447], [-0.001899, 0.196124], [9.528454, 5.881245]];
/** the routes' sheet: its height to its width, and its width in plan units */
export const SHEET_AR = uniq.h / uniq.w, SHEET_UNITS = uniq.w * FIT[0][0];

/** a point of our map (fractions of it) in plan units, and back */
export const toPlan = (u: number, v: number): [number, number] => [120 + u * 1000, 130 + v * 1000];
export const fromPlan = (X: number, Y: number): [number, number] => [(X - 120) / 1000, (Y - 130) / 1000];

/** a point of the routes' sheet on our map, and back */
export function fromMain(u: number, v: number): [number, number] {
  const px = u * uniq.w, py = v * uniq.h;
  return fromPlan(px * FIT[0][0] + py * FIT[1][0] + FIT[2][0], px * FIT[0][1] + py * FIT[1][1] + FIT[2][1]);
}
export function toMain(u: number, v: number): [number, number] {
  const [[a, c], [b, d], [e, f]] = FIT, [X, Y] = toPlan(u, v), X0 = X - e, Y0 = Y - f, det = a * d - b * c;
  return [(d * X0 - b * Y0) / det / uniq.w, (a * Y0 - c * X0) / det / uniq.h];
}

/** where a room is ringed on a floor: its own number there, else where `rooms` (by floor, on the routes' sheet) has it */
export function ringsOf(rooms: Record<string, number[][]>[], floor: number, room: string): number[][] {
  const own = roomAt(floor, room);
  return own.length ? own : (rooms[floor]?.[room] ?? []).map(([u, v]) => fromMain(u, v));
}
