// A place opens on our map (kbtu), its room ringed there: our own number where we draw it, else Uni-Q's brought over.
import { expect, it } from 'vitest';
import uniqRooms from '../../assets/map/uniq-rooms.json';
import { roomAt } from '../../lib/mapgl';
import { floorOf, roomOf, SPOTS } from '../../lib/map';
import { fromMain, openVer, ringsOf, toMain } from './planUnits';

const ROOMS = uniqRooms as unknown as Record<string, number[][]>[];
const inside = ([u, v]: number[]) => u > 0 && u < 1 && v > 0 && v < 1;

it('opens a room or a place on our map, the basement on Uni-Q’s', () => {
  expect(openVer(floorOf('305')!)).toBe('kbtu');
  expect(openVer(floorOf('Independence Hall')!)).toBe('kbtu');
  expect(openVer(floorOf('47')!)).toBe('main'); // a basement room
});

it('rings a place’s room on our map', () => {
  const f = floorOf('305')!, room = roomOf('305')!;
  const rings = ringsOf(openVer(f), f, room);
  expect(rings.length).toBeGreaterThan(0);
  rings.forEach((p) => expect(inside(p)).toBe(true));
});

it('brings Uni-Q’s points onto ours where ours numbers the same room', () => {
  // the rooms both maps number: Uni-Q's point lands by our own number (the fit's median error is ~9 of 1000 units; a
  // few rooms the two plans place differently, so ours rings its own number wherever it has one)
  const off: number[] = [];
  for (let f = 1; f <= 5; f++) for (const [room, at] of Object.entries(ROOMS[f] ?? {})) {
    const own = roomAt('kbtu', f, room);
    if (!own.length) continue;
    const [u, v] = fromMain('kbtu', at[0][0], at[0][1]);
    off.push(Math.min(...own.map(([a, b]) => Math.hypot(a - u, b - v))));
  }
  off.sort((a, b) => a - b);
  expect(off.length).toBeGreaterThan(50);
  expect(off[Math.floor(off.length / 2)]).toBeLessThan(0.02);
  expect(off.filter((d) => d < 0.05).length / off.length).toBeGreaterThan(0.9);
});

it('rings a room ours doesn’t number at Uni-Q’s point, and goes back exactly', () => {
  const only = [1, 2, 3, 4, 5].flatMap((f) => Object.keys(ROOMS[f] ?? {}).filter((r) => !roomAt('kbtu', f, r).length).map((r) => [f, r] as const))[0];
  if (only) {
    const [f, r] = only, [p] = ringsOf('kbtu', f, r);
    expect(p).toEqual(fromMain('kbtu', ROOMS[f][r][0][0], ROOMS[f][r][0][1]));
  }
  const indep = SPOTS.find((s) => s.k === 'indep')!, p = fromMain('kbtu', indep.u!, indep.v!);
  expect(inside(p)).toBe(true);
  const [u, v] = toMain('kbtu', ...p);
  expect(u).toBeCloseTo(indep.u!, 9);
  expect(v).toBeCloseTo(indep.v!, 9);
  expect(fromMain('main', 0.3, 0.4)).toEqual([0.3, 0.4]);
});
