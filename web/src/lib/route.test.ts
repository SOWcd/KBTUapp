import { describe, expect, it, vi } from 'vitest';
import { attach, hoursOn, liftRush, openAt, routes, showsOpen, type Graph } from './route';
import { at } from './time';
import plan from '../../../server/kbtu/map_graph.json';

// two floors: a corridor on each, the main stairs (g 1) at the left end, a backup-free side stairs (g 2) at the right, a lift (g 3)
const g: Graph = { ver: 0, e: [[1, 2], [2, 3], [11, 12], [12, 13], [3, 4], [13, 14], [2, 5], [12, 15]], n: [
  { id: 1, f: 1, u: 0.1, v: 0.5, k: 's', g: 1 }, { id: 2, f: 1, u: 0.5, v: 0.5 }, { id: 3, f: 1, u: 0.9, v: 0.5 }, { id: 4, f: 1, u: 0.95, v: 0.5, k: 's', g: 2 },
  { id: 5, f: 1, u: 0.5, v: 0.6, k: 'l', g: 3 },
  { id: 11, f: 2, u: 0.1, v: 0.5, k: 's', g: 1 }, { id: 12, f: 2, u: 0.5, v: 0.5 }, { id: 13, f: 2, u: 0.9, v: 0.5 }, { id: 14, f: 2, u: 0.95, v: 0.5, k: 's', g: 2 },
  { id: 15, f: 2, u: 0.5, v: 0.6, k: 'l', g: 3 },
] };

describe('routes', () => {
  it('stairs, lift and another staircase', () => {
    const a = { f: 1, u: 0.2, v: 0.52 }, b = { f: 2, u: 0.25, v: 0.52 };
    const r = routes(g, 1, { at: attach(g, a, 1), pt: a }, { at: attach(g, b, 1), pt: b });
    expect(r.map((x) => x.mode)).toEqual(['fast', 'lift']); // the right stairs are far more than 30% longer
    expect(r[0].via).toEqual([1, 1]);
    expect(r[0].legs.map((l) => [l.f, l.to])).toEqual([[1, 2], [2, undefined]]);
    const c = { f: 1, u: 0.5, v: 0.52 }, d = { f: 2, u: 0.5, v: 0.52 }; // halfway: both stairs are as near
    expect(routes(g, 1, { at: attach(g, c, 1), pt: c }, { at: attach(g, d, 1), pt: d }).map((x) => x.mode)).toEqual(['fast', 'lift', 'alt']);
  });
  it('a backup point at the start costs nothing; another staircase pays no extra for a flight it shares', () => {
    const one: Graph = { ver: 0, e: [[1, 2]], n: [{ id: 1, f: 1, u: 0.1, v: 0.5, b: true }, { id: 2, f: 1, u: 0.5, v: 0.5 }] };
    const [r] = routes(one, 1, { at: [[1, 0]], pt: { f: 1, u: 0.1, v: 0.5 } }, { at: [[2, 0]] });
    expect(r.secs).toBeCloseTo((0.4 * 250) / 1.2); // the walk, not minus the backup's 600 s it never paid
    // floor 1 -> 3: stairs 1 or 2 (as far, either side) up to floor 2, then only stairs 3; the other way shares stairs 3
    const up: Graph = { ver: 0, e: [[1, 2], [2, 3], [4, 5], [5, 6]], n: [
      { id: 1, f: 1, u: -20, v: 0, k: 's', g: 1 }, { id: 2, f: 1, u: 0.5, v: 0 }, { id: 3, f: 1, u: 21, v: 0, k: 's', g: 2 },
      { id: 4, f: 2, u: -20, v: 0, k: 's', g: 1 }, { id: 5, f: 2, u: 0.5, v: 0, k: 's', g: 3 }, { id: 6, f: 2, u: 21, v: 0, k: 's', g: 2 },
      { id: 7, f: 3, u: 0.5, v: 0, k: 's', g: 3 },
    ] };
    const ways = routes(up, 1, { at: [[2, 0]], pt: { f: 1, u: 0.5, v: 0 } }, { at: [[7, 0]] });
    expect(ways.map((x) => x.mode)).toEqual(['fast', 'alt']);
    expect(ways[1].secs).toBeCloseTo(ways[0].secs); // as long a walk, not 600 s more
  });
  it('two flights of one staircase on a floor: either goes up, neither is a way across', () => {
    const two: Graph = { ver: 0, e: [[1, 2]], n: [{ id: 1, f: 1, u: 0.1, v: 0.5, k: 's', g: 1 }, { id: 2, f: 1, u: 0.2, v: 0.5, k: 's', g: 1 }, { id: 3, f: 2, u: 0.1, v: 0.5, k: 's', g: 1 }] };
    const way = (a: number, b: number) => routes(two, 1, { at: [[a, 0]], pt: two.n[a - 1] }, { at: [[b, 0]] })[0].secs;
    expect(way(1, 2)).toBeCloseTo((0.1 * 250) / 1.2);
    expect([way(1, 3), way(2, 3)]).toEqual([20, 20]);
  });
  it('same floor: one way', () => {
    const a = { f: 1, u: 0.2, v: 0.5 }, b = { f: 1, u: 0.8, v: 0.5 };
    expect(routes(g, 1, { at: attach(g, a, 1), pt: a }, { at: attach(g, b, 1), pt: b }).length).toBe(1);
  });
  it('hours', () => {
    const n = { id: 1, f: 1, u: 0, v: 0, h: ['07:00-18:00', '07:00-10:00', ''] }, night = { ...n, h: ['22:00-07:00', '22:00-07:00', '22:00-07:00'] };
    expect(openAt(n, at(2026, 9, 15, 17, 59))).toBe(true); // a Thursday
    expect(openAt(n, at(2026, 9, 15, 18, 0))).toBe(false);
    expect(openAt(n, at(2026, 9, 17, 11, 0))).toBe(false); // Saturday
    expect(openAt(n, at(2026, 9, 18, 12, 0))).toBe(false); // Sunday
    expect(openAt(night, at(2026, 9, 15, 23, 30))).toBe(true);
    expect(openAt(night, at(2026, 9, 16, 6, 0))).toBe(true);
    const kaz = (plan as unknown as Graph).n.find((x) => x.id === 414)!, sun = at(2026, 9, 25, 13, 25); // owner, Oct 26
    expect(openAt(kaz, sun)).toBe(true); // a way out on an exam Sunday
    expect(showsOpen(kaz, sun)).toBe(false); // but shown closed
    expect(showsOpen(kaz, at(2026, 9, 26, 13, 25))).toBe(true);
  });
  it('the nearest exit from 424 is down the central stairs and across the yard (owner, Oct 17)', () => {
    const real = plan as unknown as Graph, ar = 2965 / 3307, p = { f: 4, u: 0.503, v: 0.4385 };
    const a = { at: attach(real, p, ar, '424'), pt: p };
    const exits = real.n.filter((x) => x.k === 'x' && !x.b).map((x) => ({ x, r: routes(real, ar, a, { at: [[x.id, 0]] })[0] }));
    const best = exits.sort((p, q) => p.r.secs - q.r.secs)[0];
    expect(best.x.id).toBe(414); // Kazybek bi, not Panfilov's by the east stairs
    expect(best.r.via[0]).toBe(8);
  });
  it('the lift way rides the lift at hand and takes the stairs by it, no walk to the far wing (owner, Oct 24)', () => {
    const real = plan as unknown as Graph, ar = 2965 / 3307, p = { f: 3, u: 0.4983, v: 0.8634 }, canteen = { f: 0, u: 0.552, v: 0.602 };
    const lift = routes(real, ar, { at: attach(real, p, ar, '351'), pt: p }, { at: attach(real, canteen, ar), pt: canteen }).find((r) => r.mode === 'lift')!;
    const ride = lift.legs.find((l) => l.up?.k === 'l')!;
    expect(ride.f).toBe(3);
    expect(ride.up!.u).toBeGreaterThan(0.5); // the central lift by 348, not a wing's
    expect(ride.up!.u).toBeLessThan(0.6);
  });
  it('a lift way to the basement corner no lift reaches: a lift, then the flight (review, Oct 24)', () => {
    const real = plan as unknown as Graph, ar = 2965 / 3307, d = real.n.find((n) => n.r?.includes('384'))!, n23 = real.n.find((n) => n.id === 23)!;
    const p = { f: d.f, u: d.u, v: d.v }, q = { f: n23.f, u: n23.u, v: n23.v };
    const lift = routes(real, ar, { at: attach(real, p, ar, '384'), pt: p }, { at: [[23, 0]], pt: q }).find((r) => r.mode === 'lift');
    expect(lift?.legs.some((l) => l.up?.k === 'l')).toBe(true);
  });
  it('lift rush only in weekday breaks between classes (owner, Oct 24)', () => {
    expect(liftRush(at(2026, 9, 21, 10, 50))).toBe(true); // Wednesday
    expect(liftRush(at(2026, 9, 21, 11, 2))).toBe(true);
    expect(liftRush(at(2026, 9, 21, 11, 20))).toBe(false);
    expect(liftRush(at(2026, 9, 21, 22, 50))).toBe(false); // night
    expect(liftRush(at(2026, 9, 24, 18, 50))).toBe(false); // Saturday evening (his screenshot)
    expect(liftRush(at(2026, 9, 25, 10, 50))).toBe(false); // Sunday
  });
  it("reads Almaty time whatever the phone's zone (an old tz database puts Almaty at UTC+6)", () => {
    const n = { id: 1, f: 1, u: 0, v: 0, h: ['07:00-18:00', '07:00-10:00', ''] };
    for (const tz of ['Asia/Omsk', 'America/New_York', 'UTC']) {
      vi.stubEnv('TZ', tz);
      try {
        expect(openAt(n, at(2026, 9, 15, 17, 30))).toBe(true); // Thursday 17:30 in Almaty: 18:30 in Omsk, 07:30 in New York
        expect(openAt(n, at(2026, 9, 15, 18, 0))).toBe(false);
        expect(openAt(n, at(2026, 9, 17, 9, 30))).toBe(true); // Saturday 09:30: still Friday 23:30 in New York
        expect(hoursOn(n, at(2026, 9, 18, 1, 0))).toBe(''); // Sunday 01:00: still Saturday in UTC
        expect(liftRush(at(2026, 9, 21, 10, 50))).toBe(true); // Wednesday's break: 11:50 in Omsk, no break there
        expect(liftRush(at(2026, 9, 21, 6, 50))).toBe(false); // before the first classes: 07:50 in Omsk
      } finally { vi.unstubAllEnvs(); }
    }
  });
});
