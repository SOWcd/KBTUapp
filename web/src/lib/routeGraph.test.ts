import { expect, it } from 'vitest';
import ours from '../../../server/kbtu/map_graph_kbtu.json';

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
  for (let f = 1; f <= 5; f++) {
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
      for (const [c, d] of lines) {
        const x = cross(a, b, c, d);
        if (x && ![a, b].some((e) => atDoor(e) && Math.hypot(e[0] - x[0], e[1] - x[1]) < 16)) { bad.push(`floor ${f}: ${i}-${j} at (${x.map(Math.round)})`); break; }
      }
    }
  }
  expect(bad.slice(0, 10)).toEqual([]);
});
