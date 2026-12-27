// A place's room is ringed on our map: our own number where we draw it, else the routes' sheet's point brought over.
import { expect, it } from 'vitest';
import uniqRooms from '../../assets/map/uniq-rooms.json';
import graph from '../../../../server/kbtu/map_graph_kbtu.json';
import { FLOORS, roomAt } from '../../lib/mapgl';
import { floorOf, roomOf, SPOTS } from '../../lib/map';
import { labelsOn } from './versions';
import { fromMain, fromMainOn, ringsOf, toMainOn } from './planUnits';

const ROOMS = uniqRooms as unknown as Record<string, number[][]>[];
const inside = ([u, v]: number[]) => u > 0 && u < 1 && v > 0 && v < 1;

it('the basement is drawn on our map: each of its rooms is numbered there, but 47', () => {
  const f = floorOf('47')!;
  expect(FLOORS).toContain(f);
  for (const room of Object.keys(ROOMS[f])) if (room !== '47') expect(roomAt(f, room), room).not.toEqual([]);
});

it('every point of the routes is on our map, whatever its floor: no step has another map to go to', () => {
  for (const n of graph.n) {
    expect(FLOORS).toContain(n.f);
    expect(inside(fromMain(n.u, n.v)), `${n.id}`).toBe(true);
  }
});

it('rings a place’s room on our map', () => {
  const f = floorOf('305')!, room = roomOf('305')!;
  const rings = ringsOf(ROOMS, f, room);
  expect(rings.length).toBeGreaterThan(0);
  rings.forEach((p) => expect(inside(p)).toBe(true));
});

it('brings Uni-Q’s points onto ours where ours numbers the same room', () => {
  // the rooms both maps number: Uni-Q's point lands by our own number (the fit's median error is ~9 of 1000 units; a
  // few rooms the two plans place differently, so ours rings its own number wherever it has one)
  const off: number[] = [];
  for (let f = 0; f <= 5; f++) for (const [room, at] of Object.entries(ROOMS[f] ?? {})) {
    const own = roomAt(f, room);
    if (!own.length) continue;
    const [u, v] = fromMain(at[0][0], at[0][1]);
    off.push(Math.min(...own.map(([a, b]) => Math.hypot(a - u, b - v))));
  }
  off.sort((a, b) => a - b);
  expect(off.length).toBeGreaterThan(50);
  expect(off[Math.floor(off.length / 2)]).toBeLessThan(0.02);
  expect(off.filter((d) => d < 0.05).length / off.length).toBeGreaterThan(0.9);
});

it('rings a room ours doesn’t number at Uni-Q’s point, and goes back exactly', () => {
  const only = [0, 1, 2, 3, 4, 5].flatMap((f) => Object.keys(ROOMS[f] ?? {}).filter((r) => !roomAt(f, r).length).map((r) => [f, r] as const))[0];
  if (only) {
    const [f, r] = only, [p] = ringsOf(ROOMS, f, r);
    expect(p).toEqual(fromMain(ROOMS[f][r][0][0], ROOMS[f][r][0][1]));
  }
  const indep = SPOTS.find((s) => s.k === 'indep')!, p = fromMain(indep.u!, indep.v!);
  expect(inside(p)).toBe(true);
  const [u, v] = toMainOn('kbtu', ...p);
  expect(u).toBeCloseTo(indep.u!, 9);
  expect(v).toBeCloseTo(indep.v!, 9);
});

it('a route drawn on Uni-Q’s or the 2023 plan: a point tapped there goes back to the routes’ sheet exactly', () => {
  const indep = SPOTS.find((s) => s.k === 'indep')!;
  for (const ver of ['main', 'old', 'kbtu'] as const) {
    const [u, v] = toMainOn(ver, ...fromMainOn(ver, indep.u!, indep.v!));
    expect(u, ver).toBeCloseTo(indep.u!, 9);
    expect(v, ver).toBeCloseTo(indep.v!, 9);
  }
});

it('the 2023 plan names a place by our map\u2019s own word, in the app\u2019s language: nothing printed but numbers', () => {
  for (let f = 1; f <= 5; f++) for (const { t } of labelsOn('old', f, false, (k) => `=${k}`)) expect(t).toMatch(/^(=|\d)/);
});
