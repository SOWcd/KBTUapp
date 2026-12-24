// Two frames: our map's, and the sheet the rooms' coordinates, the named places and the routes' graph are written in
// (uniq-rooms.json, map_graph_kbtu.json: Uni-Q's plan), fitted to ours by its room numbers (median error ~9 of 1000
// units). Plan units (the 2023 plan's): ours is a 1000-unit square at (120, 130) of them, the 2023 redraw 1240 units
// square, Uni-Q's sheet is the routes' sheet; a flaw's spot is kept in these, and switching maps keeps the place by them.
import uniq from '../../assets/map/uniq-tiles.json';
import { FRAMES, roomAt, type Ver } from '../../lib/mapgl';

const FIT = [[0.186469, 0.000447], [-0.001899, 0.196124], [9.528454, 5.881245]];
/** the routes' sheet: its height to its width, and its width in plan units */
export const SHEET_AR = uniq.h / uniq.w, SHEET_UNITS = uniq.w * FIT[0][0];

/** a point of our map (fractions of it) in plan units, and back */
export const toPlan = (u: number, v: number): [number, number] => [120 + u * 1000, 130 + v * 1000];
export const fromPlan = (X: number, Y: number): [number, number] => [(X - 120) / 1000, (Y - 130) / 1000];

/** each map's width in plan units */
export const UNITS: Record<Ver, number> = { kbtu: 1000, old: 1240, main: SHEET_UNITS };
/** a point of map `ver` in plan units, and back */
export function toPlanOf(ver: Ver, u: number, v: number): [number, number] {
  if (ver === 'kbtu') return toPlan(u, v);
  if (ver === 'old') return [u * 1240, v * 1240];
  const px = u * uniq.w, py = v * uniq.h;
  return [px * FIT[0][0] + py * FIT[1][0] + FIT[2][0], px * FIT[0][1] + py * FIT[1][1] + FIT[2][1]];
}
export function fromPlanOf(ver: Ver, X: number, Y: number): [number, number] {
  if (ver === 'kbtu') return fromPlan(X, Y);
  if (ver === 'old') return [X / 1240, Y / 1240];
  const [[a, c], [b, d], [e, f]] = FIT, X0 = X - e, Y0 = Y - f, det = a * d - b * c;
  return [(d * X0 - b * Y0) / det / uniq.w, (a * Y0 - c * X0) / det / uniq.h];
}
/** a point of map `a` as map `b` shows it: the building's middle on its middle, at one scale. The camera's own way from
 *  sheet to sheet: the fit above follows the room numbers and stretches Uni-Q's sheet 5% in height, a camera can't */
const MID = { kbtu: fromPlanOf('kbtu', 620, 630), old: fromPlanOf('old', 620, 630), main: fromPlanOf('main', 620, 630) };
export function across(a: Ver, b: Ver, u: number, v: number): [number, number] {
  const k = UNITS[a] / UNITS[b];
  return [MID[b][0] + (u - MID[a][0]) * k, MID[b][1] + ((v - MID[a][1]) * k * FRAMES[a].ar) / FRAMES[b].ar];
}
/** a point of the routes' sheet (Uni-Q's) on map `ver` */
export const fromMainOn = (ver: Ver, u: number, v: number): [number, number] => (ver === 'main' ? [u, v] : fromPlanOf(ver, ...toPlanOf('main', u, v)));
/** a point of map `ver` on the routes' sheet */
export const toMainOn = (ver: Ver, u: number, v: number): [number, number] => (ver === 'main' ? [u, v] : fromPlanOf('main', ...toPlanOf(ver, u, v)));

/** a point of the routes' sheet on our map */
export const fromMain = (u: number, v: number): [number, number] => fromPlan(...toPlanOf('main', u, v));

/** where a room is ringed on a floor: its own number there, else where `rooms` (by floor, on the routes' sheet) has it */
export function ringsOf(rooms: Record<string, number[][]>[], floor: number, room: string): number[][] {
  const own = roomAt(floor, room);
  return own.length ? own : (rooms[floor]?.[room] ?? []).map(([u, v]) => fromMain(u, v));
}
