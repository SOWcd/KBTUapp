import { expect, it } from 'vitest';
import ours from '../../../server/kbtu/map_graph_kbtu.json';
import { attach, routes, type Graph } from './route';

type P = [number, number];
/** where segments a-b and c-d cross, if they do */
function cross(a: P, b: P, c: P, d: P): P | null {
  const r = [b[0] - a[0], b[1] - a[1]], s = [d[0] - c[0], d[1] - c[1]], den = r[0] * s[1] - r[1] * s[0];
  if (!den) return null;
  const t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den, u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den;
  return t > 0 && t < 1 && u >= 0 && u <= 1 ? [a[0] + t * r[0], a[1] + t * r[1]] : null;
}

// a door's own way goes straight out through its wall, which is drawn whole (the door a mark on its top): up to 14 units
it("our map's route graph: no way crosses a wall, a column or glass, but through its own door", async () => {
  const { shapes, fromMain, ENTRANCES } = await import('../../tools/map/graph.mjs' as string);
  const geo = import.meta.glob('/tools/map/floor-*.svg', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
  const by = new Map(ours.n.map((n) => [n.id, n]));
  const bad: string[] = [];
  // the basement too, inside its shell (the floor file's "base"): its yard, canteen and north hall are Uni-Q's ways
  const base = (/ id="base" d="([^"]*)"/.exec(geo['/tools/map/floor-0.svg'])![1].match(/[\d.]+ [\d.]+/g) ?? []).map((q) => q.split(' ').map(Number) as P);
  const inBase = ([x, y]: P) => base.reduce((odd, [bx, by], k) => { const [ax, ay] = base[(k + base.length - 1) % base.length]; return (ay > y) !== (by > y) && x < ax + ((y - ay) * (bx - ax)) / (by - ay) ? !odd : odd; }, false);
  for (let f = 0; f <= 5; f++) {
    const s = shapes(geo[`/tools/map/floor-${f}.svg`]);
    const lines: [P, P][] = [];
    for (const [p] of s.walls as [P[], number][]) for (let k = 0; k + 1 < p.length; k++) lines.push([p[k], p[k + 1]]);
    for (const p of s.fills as P[][]) for (let k = 0; k + 1 < p.length; k++) lines.push([p[k], p[k + 1]]);
    const doors = [...s.doors, ...(ENTRANCES[f] ?? [])].map((p: P[]): P => [(p[0][0] + p[p.length - 1][0]) / 2, (p[0][1] + p[p.length - 1][1]) / 2]);
    const atDoor = (q: P) => doors.some((d: P) => Math.hypot(d[0] - q[0], d[1] - q[1]) < 0.5);
    for (const [i, j] of ours.e) {
      const A = by.get(i)!, B = by.get(j)!;
      if (A.f !== f || B.f !== f) continue;
      const a = fromMain(A.u, A.v) as P, b = fromMain(B.u, B.v) as P;
      if (!f && !(inBase([a[0], a[1] + 6]) && inBase([b[0], b[1] + 6]))) continue; // + 6: a door's mark is drawn up its wall
      for (const [c, d] of lines) {
        const x = cross(a, b, c, d);
        if (x && ![a, b].some((e) => atDoor(e) && Math.hypot(e[0] - x[0], e[1] - x[1]) < 16)) { bad.push(`floor ${f}: ${i}-${j} at (${x.map(Math.round)})`); break; }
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
