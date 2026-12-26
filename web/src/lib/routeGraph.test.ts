import { expect, it } from 'vitest';
import ours from '../../../server/kbtu/map_graph_kbtu.json';
import { attach, routes, type Graph } from './route';
import { goesUp, linePath } from './routeLine';
import { locate } from './map';
import uniqRooms from '../assets/map/uniq-rooms.json';
import { areasOf, inArea } from './mapgl';
import { fromMain as onOurs } from '../screens/map/planUnits';

type P = [number, number];
/** where segments a-b and c-d cross, if they do */
function cross(a: P, b: P, c: P, d: P): P | null {
  const r = [b[0] - a[0], b[1] - a[1]], s = [d[0] - c[0], d[1] - c[1]], den = r[0] * s[1] - r[1] * s[0];
  if (!den) return null;
  const t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den, u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den;
  return t > 0 && t < 1 && u >= 0 && u <= 1 ? [a[0] + t * r[0], a[1] + t * r[1]] : null;
}

const geo = import.meta.glob('/tools/map/floor-*.svg', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
/** a floor's walls, columns and glass as segments, its doors' middles, and whether a point is on a flight */
async function wallsOf(f: number) {
  const { shapes, ENTRANCES } = await import('../../tools/map/graph.mjs' as string);
  const s = shapes(geo[`/tools/map/floor-${f}.svg`]), lines: [P, P][] = [];
  for (const p of [...(s.walls as [P[], number][]).map(([p]) => p), ...(s.fills as P[][])]) for (let k = 0; k + 1 < p.length; k++) lines.push([p[k], p[k + 1]]);
  const doors: P[] = [...s.doors, ...(ENTRANCES[f] ?? [])].map((p: P[]): P => [(p[0][0] + p[p.length - 1][0]) / 2, (p[0][1] + p[p.length - 1][1]) / 2]);
  // a railing's line under a flight is no wall to who walks the flight
  const onFlight = ([x, y]: P) => (s.steps as P[][]).some((p) => x >= Math.min(...p.map((q) => q[0])) && x <= Math.max(...p.map((q) => q[0])) && y >= Math.min(...p.map((q) => q[1])) && y <= Math.max(...p.map((q) => q[1])));
  return { lines, doors, onFlight };
}

// a door's own way goes straight out through its wall, which is drawn whole (the door a mark on its top): up to 14 units
it("our map's route graph: no way crosses a wall, a column or glass, but through its own door", async () => {
  const { fromMain } = await import('../../tools/map/graph.mjs' as string);
  const by = new Map(ours.n.map((n) => [n.id, n]));
  const bad: string[] = [];
  // the basement too, inside its shell (the floor file's "base"): its yard, canteen and north hall are Uni-Q's ways
  const base = (/ id="base" d="([^"]*)"/.exec(geo['/tools/map/floor-0.svg'])![1].match(/[\d.]+ [\d.]+/g) ?? []).map((q) => q.split(' ').map(Number) as P);
  const inBase = ([x, y]: P) => base.reduce((odd, [bx, by], k) => { const [ax, ay] = base[(k + base.length - 1) % base.length]; return (ay > y) !== (by > y) && x < ax + ((y - ay) * (bx - ax)) / (by - ay) ? !odd : odd; }, false);
  for (let f = 0; f <= 5; f++) {
    const { lines, doors, onFlight } = await wallsOf(f);
    const atDoor = (q: P) => doors.some((d: P) => Math.hypot(d[0] - q[0], d[1] - q[1]) < 0.5);
    for (const [i, j] of ours.e) {
      const A = by.get(i)!, B = by.get(j)!;
      if (A.f !== f || B.f !== f) continue;
      const a = fromMain(A.u, A.v) as P, b = fromMain(B.u, B.v) as P;
      if (!f && !(inBase([a[0], a[1] + 6]) && inBase([b[0], b[1] + 6]))) continue; // + 6: a door's mark is drawn up its wall
      for (const [c, d] of lines) {
        const x = cross(a, b, c, d);
        if (x && !onFlight(x) && ![a, b].some((e) => atDoor(e) && Math.hypot(e[0] - x[0], e[1] - x[1]) < 16)) { bad.push(`floor ${f}: ${i}-${j} at (${x.map(Math.round)})`); break; }
      }
    }
  }
  expect(bad.slice(0, 10)).toEqual([]);
});

// the basement's wings and south row are drawn and routed as the floors above: every room there has its way up
it('the basement of ours: a way from its rooms up to floor 1 and across to another wing', () => {
  const g = { ...ours, ver: 0 } as unknown as Graph, AR = 5930 / 6613; // Uni-Q's sheet, the graph's fractions
  const room = (f: number, r: string) => { const pt = g.n.find((n) => n.f === f && n.r?.includes(r))!; expect(pt, r).toBeTruthy(); return { at: attach(g, pt, AR, r), pt }; };
  const numbered = new Set(ours.n.filter((n) => n.f === 0).flatMap((n) => (n as { r?: string[] }).r ?? []));
  expect(numbered.size).toBeGreaterThan(70);
  for (const r of ['1', '36', '47', '53', '69', '94', '868c']) {
    const up = routes(g, AR, room(0, r), room(1, '140'));
    expect(up.length, r).toBeGreaterThan(0);
    expect([up[0].legs[0].f, up[0].legs[up[0].legs.length - 1].f], r).toEqual([0, 1]);
  }
  expect(routes(g, AR, room(0, '94'), room(0, '1')).length).toBeGreaterThan(0); // west wing to east
});

// Al-Farabi Hall's wing on floor 4 once had only its lift, then its stairs too: never no way; and every printed room's ways in well under a second each, as a weak phone needs (a full scan per step took ~0.4 s)
it('every room of the plan has a way from the basement, Al-Farabi Hall by stairs too, and quickly', () => {
  const g = { ...ours, ver: 0 } as unknown as Graph, AR = 5930 / 6613;
  const rooms = uniqRooms as unknown as Record<string, number[][]>[];
  const end = (f: number, r: string) => { const pt = { f, u: rooms[f][r][0][0], v: rooms[f][r][0][1] }; return { at: attach(g, pt, AR, r), pt }; };
  const from = end(0, '94'), none: string[] = [];
  for (let f = 0; f < rooms.length; f++) for (const r of Object.keys(rooms[f])) if (!routes(g, AR, from, end(f, r)).length) none.push(r);
  expect(none).toEqual([]);
  expect(routes(g, AR, from, end(4, '470')).map((x) => x.mode)).toContain('fast');
  const out = g.n.find((n) => n.k === 'x' && n.name === '\u0422\u043e\u043b\u0435 \u0431\u0438')!; // Tole bi
  expect(routes(g, AR, end(4, '470'), { at: [[out.id, 0]] }).length).toBeGreaterThan(0);
}, 30_000);

// ---- the way as it is drawn (routeLine.ts) ----
const G = { ...ours, ver: 0 } as unknown as Graph, AR = 5930 / 6613, ROOMS = uniqRooms as unknown as Record<string, number[][]>[];
const at = (r: string) => { const pt = locate(r, ROOMS, G.n, AR)!; return { at: attach(G, pt, AR, pt.room), pt }; };
const names = ROOMS.flatMap((f) => Object.keys(f)).filter((r) => locate(r, ROOMS, G.n, AR));
const places = [...names, ...G.n.filter((n) => n.k === 'x').map((n) => n.name!), 'Canteen', 'Halyk', 'Independence Hall'];

it('a way is drawn through no wall but at a door, whatever rooms, entrances and halls it joins', async () => {
  const { fromMain } = await import('../../tools/map/graph.mjs' as string);
  const walls = await Promise.all([0, 1, 2, 3, 4, 5].map(wallsOf)), seen = new Set<string>(), bad: string[] = [];
  places.forEach((a, i) => {
    for (let j = i % 29; j < places.length; j += 29) for (const r of routes(G, AR, at(a), at(places[j]))) for (const { f, line } of r.legs) {
      const p = line.map(({ u, v }) => fromMain(u, v) as P);
      for (let k = 0; k + 1 < p.length; k++) {
        const key = `${f}:${p[k].map(Math.round)}-${p[k + 1].map(Math.round)}`;
        if (seen.has(key)) continue;
        seen.add(key);
        for (const [c, d] of walls[f].lines) {
          const x = cross(p[k], p[k + 1], c, d);
          if (x && !walls[f].onFlight(x) && !walls[f].doors.some((e) => Math.hypot(e[0] - x[0], e[1] - x[1]) < 16)) { bad.push(`${a}-${places[j]} ${key} at (${x.map(Math.round)})`); break; }
        }
      }
    }
  });
  expect(seen.size).toBeGreaterThan(1000);
  expect(bad.slice(0, 10)).toEqual([]);
}, 120_000);

it('a straight corridor is a straight line on every floor: out of the door, along the middle, in at the other', () => {
  const long = (i: number) => { const [a, b, c, d] = G.a![i]; return Math.hypot(a - c, (b - d) * AR) > 0.12; }; // a corridor, not a lobby
  for (let f = 0; f <= 5; f++) {
    const doors = names.flatMap((r) => { const d = G.n.find((n) => n.f === f && n.r?.includes(r)); return d ? [{ r, d }] : []; });
    let n = 0;
    for (const a of doors) for (const b of doors) {
      if (a.d.id >= b.d.id || !a.d.on?.some((i) => b.d.on?.includes(i) && long(i))) continue;
      expect(routes(G, AR, at(a.r), at(b.r))[0].legs[0].line.length, `${a.r}-${b.r}`).toBeLessThanOrEqual(4);
      n++;
    }
    expect(n, `floor ${f}`).toBeGreaterThan(5);
  }
}, 60_000);

it('134 to 111: one straight line past 120 and the entrance, its two corners rounded', () => {
  const { line } = routes(G, AR, at('134'), at('111'))[0].legs[0];
  expect(line).toHaveLength(4);
  expect(linePath(line, AR).match(/Q/g)).toHaveLength(2);
  expect([goesUp(line, AR), goesUp([...line].reverse(), AR)]).toEqual([true, false]); // "You are here" under its point, "111" over its own
});

// the ways as main's graph finds them (staircase 100 shut): from, to, [way, seconds, stairs and lifts]...
it('the drawing changes no way and no time', () => {
  const was: [string, string, ...[string, number, string][]][] = [
    ['134', '111', ['fast', 70.9, '']],
    ['100', '136', ['fast', 118.4, '']],
    ['148', '152', ['fast', 43.1, '']],
    ['212', '240', ['fast', 87.2, '']],
    ['305', '349', ['fast', 168.8, '']],
    ['305', '47', ['fast', 241.4, '7,7,7,7'], ['lift', 273.7, '12,12'], ['alt', 254.3, '4,4,4,4']],
    ['94', '1', ['fast', 357.4, '']],
    ['415', '470', ['fast', 190.2, '4,4,1,1'], ['lift', 319.4, '12,12,10,10']],
    ['501', '523', ['fast', 95.7, '']],
    ['251', '305', ['fast', 246.7, '1,1'], ['lift', 303, '10,10'], ['alt', 250.6, '106,106']],
  ];
  for (const [a, b, ...ways] of was) expect(routes(G, AR, at(a), at(b)).map((r) => [r.mode, Math.round(r.secs * 10) / 10, r.via.join()]), `${a}-${b}`).toEqual(ways);
});

// the staircase between 105 and 110 is shut on every floor (graph.mjs CLOSED), as the owner marked it
it('no way takes the shut staircase; the one across the corridor stays', () => {
  const stairs = ours.n.filter((n) => n.k === 's').map((n) => onOurs(n.u, n.v));
  const by = (x: number, y: number) => stairs.filter(([u, v]) => Math.hypot(u - x, v - y) < 0.03).length;
  expect(by(0.811, 0.184)).toBe(0);
  expect(by(0.884, 0.148)).toBeGreaterThan(0);
  // the east wing still has stairs: from floor 3 down to the basement, and from floor 1
  const g = { ...ours, ver: 0 } as unknown as Graph, AR = 5930 / 6613;
  const end = (f: number, r: string) => { const pt = g.n.find((n) => n.f === f && n.r?.includes(r))!; return { at: attach(g, pt, AR, r), pt }; };
  for (const [f, r] of [[3, '305'], [1, '105']] as const) expect(routes(g, AR, end(f, r), end(0, '47'))[0].mode, r).toBe('fast');
  // nor walks into its stairwell on any floor
  const near = ['8', '47', '105', '110', '211', '215', '307', '311', '401', '403'];
  for (const a of near) for (const b of near) if (a !== b) for (const r of routes(g, AR, at(a), at(b))) for (const l of r.legs) for (const { u, v } of l.pts) {
    const [x, y] = onOurs(u, v);
    expect(x > 0.785 && x < 0.841 && y > 0.16 && y < 0.196, `${a}-${b} floor ${l.f}`).toBe(false);
  }
});

// the level door by Halyk Co-working: drawn on floor 1, open to the yard, as the owner's graph has it
it('Halyk Co-working goes straight out to the yard and Kazybek bi, and back in; 424 leaves the same way', () => {
  const kazybek = '\u041a\u0430\u0437\u044b\u0431\u0435\u043a \u0431\u0438';
  for (const [a, b] of [['Halyk', kazybek], [kazybek, 'Halyk']]) {
    const [way] = routes(G, AR, at(a), at(b));
    expect(way.via, a).toEqual([13, 13]);
    expect(way.secs, a).toBeLessThan(90);
  }
  // and it takes no lift way that spares flights from who is far from it
  expect(routes(G, AR, at('1'), at('729')).map((r) => r.mode)).toContain('lift');
  const exits = G.n.filter((n) => n.k === 'x' && !n.b && !n.e).map((x) => ({ x, r: routes(G, AR, at('424'), { at: [[x.id, 0]] })[0] }));
  expect(exits.sort((p, q) => p.r.secs - q.r.secs)[0].x.name).toBe(kazybek);
});

// the owner, Dec 24: from Halyk's lobby one can walk to the corridor east of it; the amphitheater's three doors to the street are kept shut
it('Halyk Co-working to the women\u2019s toilet: along floor 1; no way through the student amphitheater\u2019s street doors', () => {
  const wc = '\u0416\u0435\u043d\u0441\u043a\u0438\u0439 \u0442\u0443\u0430\u043b\u0435\u0442 \u0443 Halyk';
  const [way] = routes(G, AR, at('Halyk'), at(wc));
  expect(way.via).toEqual([]);
  expect(way.secs).toBeLessThan(80);
  const doors = G.n.filter((n) => n.f === 1).map((n) => onOurs(n.u, n.v)).filter(([u, v]) => u > 0.42 && u < 0.58 && v < 0.21);
  expect(doors).toEqual([]);
});

/** the points of floor `f` a way from a to b is drawn along, in units of our map */
const drawnOn = (a: string, b: string, f: number) => routes(G, AR, at(a), at(b))[0].legs.filter((l) => l.f === f).flatMap((l) => l.line.map(({ u, v }) => onOurs(u, v)));

/** the ways between neighbouring points on floor `f` that cross the line from p to q (fractions of our map) */
const crossing = (f: number, p: P, q: P) => {
  const by = new Map(G.n.map((n) => [n.id, n]));
  return G.e.filter(([i, j]) => { const a = by.get(i)!, b = by.get(j)!; return a.f === f && b.f === f && cross(onOurs(a.u, a.v) as P, onOurs(b.u, b.v) as P, p, q); });
};

// the owner, Dec 25 and 26: on floor 1 one walks from the block by Tole bi east to 143, though the plan leaves a gap; its west end, between
// 151 and 152, is shut, so 156 and its stairs are reached over other floors; on floor 4 neither side is open
it('floor 1 goes east past Tole bi to 143, never out of the shut end between 151 and 152; floor 4 through neither', () => {
  const tole = '\u0422\u043e\u043b\u0435 \u0431\u0438', panfilov = '\u041f\u0430\u043d\u0444\u0438\u043b\u043e\u0432\u0430';
  expect(routes(G, AR, at(tole), at('143'))[0].via).toEqual([]);
  expect(crossing(1, [0.32, 0.7], [0.32, 0.9])).toEqual([]);
  for (const u of [0.222, 0.768]) expect(crossing(4, [u, 0.755], [u, 0.82]), `${u}`).toEqual([]);
  // on foot from either side: over the basement; and floor 5 from Panfilov's door, the way he sent, by other stairs
  for (const a of [tole, '151', '152', '143']) for (const [p, q] of [[a, '156'], ['156', a]]) expect(routes(G, AR, at(p), at(q))[0]?.legs.map((l) => l.f), `${p}-${q}`).toEqual([1, 0, 1]);
  for (const b of ['520', '521', '522', '523']) for (const r of routes(G, AR, at(panfilov), at(b))) expect(r.legs[0].up && [6, 118].includes(r.legs[0].up.g!), `${b} ${r.mode}`).toBeFalsy();
});

// the owner, Dec 25: to 264 over floor 3 or along the basement, never straight up from floor 1
it('264 and its neighbours: over floor 3 or along the basement, by stairs and by lift', () => {
  for (const a of ['\u0422\u043e\u043b\u0435 \u0431\u0438', '146', '143', '156', '154']) for (const b of ['264', '262', '258', '254'])
    for (const r of routes(G, AR, at(a), at(b))) expect(r.legs.some((l) => l.f === 0 || l.f === 3), `${a}-${b} ${r.mode}: ${r.legs.map((l) => l.f)}`).toBe(true);
});

// the owner, Dec 26: the stairs by 156 are open; what is shut is floor 2's way from them, and the lift by them, into the wing with 264
it('the stairs by 156 go to the basement, 252 and floor 3, but not into the wing with 264 on floor 2', () => {
  for (const [b, floors] of [['60', [1, 0]], ['252', [1, 2]], ['358', [1, 3]]] as const) {
    const [way] = routes(G, AR, at('156'), at(b));
    expect([way.legs.map((l) => l.f), new Set(way.via)], b).toEqual([floors, new Set([6])]);
  }
  expect(crossing(2, [0.253, 0.8], [0.253, 0.845])).toEqual([]);
});

// the owner, Dec 25: the door between the library's hall and the stairs before that wing is kept shut
it('floor 1: no way through the shut door between 157 and 156', () => {
  expect(crossing(1, [0.22, 0.77], [0.22, 0.85])).toEqual([]);
  for (const r of routes(G, AR, at('158'), at('156'))) expect(r.legs.length, r.mode).toBeGreaterThan(1);
});

// the owner, Dec 25: columns stand along both sides of the grand staircase by Press Center Abay; one walks onto it from its foot
it('the grand staircase is walked onto from its foot, between its columns', () => {
  const line = drawnOn('Independence Hall', 'Halyk', 2), up = line.findIndex(([u, v]) => u > 0.48 && u < 0.522 && v < 0.416);
  expect(up).toBeGreaterThan(0);
  expect(line[up - 1][0]).toBeCloseTo(line[up][0], 2); // straight up it
  expect(line[up - 1][1]).toBeGreaterThan(0.43); // from under it
});

// the DIT wing's door is marked no entry: only who goes to its rooms walks its corridor, by its own staircase
it('no way passes through the staff wing on floor 1', () => {
  const staff = new Set(G.n.filter((n) => n.f === 1 && n.b && !n.k).map((n) => n.id));
  expect(staff.size).toBeGreaterThan(20);
  for (const [a, b] of [['161', '305'], ['164', '305'], ['158', '103'], ['160', '\u041a\u0430\u0437\u044b\u0431\u0435\u043a \u0431\u0438']])
    for (const r of routes(G, AR, at(a), at(b))) expect(r.legs.some((l) => l.pts.some((p) => p.node && staff.has(p.node.id))), `${a}-${b}`).toBe(false);
  expect(routes(G, AR, at('180'), at('305')).length).toBeGreaterThan(0);
});

it('a way on one floor walks past a staircase of two flights, not through it', () => {
  for (const [a, b] of [['251', '251a'], ['344', '349b']]) {
    const [way] = routes(G, AR, at(a), at(b)), pts = way.legs.flatMap((l) => l.pts);
    expect(way.legs, `${a}-${b}`).toHaveLength(1);
    const walk = pts.slice(1).reduce((s, p, i) => s + Math.hypot(p.u - pts[i].u, (p.v - pts[i].v) * AR) * 250 / 1.2, 0);
    expect(way.secs, `${a}-${b}`).toBeGreaterThan(walk - 0.1); // every metre of it is walked, none is free
  }
});

it("each library and 729 is a route's end: the way comes into that very room", () => {
  const g = { ...ours, ver: 0 } as unknown as Graph, AR = 5930 / 6613;
  const rooms = uniqRooms as unknown as Record<string, number[][]>[];
  const door = g.n.find((n) => n.k === 'x' && n.name === '\u0422\u043e\u043b\u0435 \u0431\u0438')!; // Tole bi
  for (const [f, r] of [[1, '158'], [1, '164'], [1, '161'], [2, '729']] as const) {
    const pt = { f, u: rooms[f][r][0][0], v: rooms[f][r][0][1] }, [area] = areasOf(f, r);
    const [way] = routes(g, AR, { at: [[door.id, 0]], pt: door }, { at: attach(g, pt, AR, r), pt });
    const leg = way.legs[way.legs.length - 1], before = leg.pts[leg.pts.length - 2];
    expect(inArea(area, ...onOurs(pt.u, pt.v)), `${r}: its point`).toBe(true);
    // through its own door, or a step past the last corridor point (an open doorway's threshold) is inside
    const named = leg.pts.some((p) => p.node?.r?.includes(r)), step = onOurs(before.u + (pt.u - before.u) * 0.1, before.v + (pt.v - before.v) * 0.1);
    expect(named || inArea(area, ...step), `${r}: the way in`).toBe(true);
  }
});
