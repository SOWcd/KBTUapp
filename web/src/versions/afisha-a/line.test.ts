import { describe, expect, it } from 'vitest';
import { build, type Slot } from './line';
import { at, dayNo } from '../../lib/time';

const NOW = at(2026, 10, 25, 10, 0); // Wednesday 25 Nov 2026, 10:00
const h = (hour: number, min = 0, day = 25) => at(2026, 10, day, hour, min);
const ev = (id: number, startsAt: number, endsAt: number | null = null, my: 'going' | null = null) =>
  ({ id, startsAt, endsAt, status: 'published' as const, my: my && { status: my } as never });
const cls = (subject: string, b: number, e: number): Slot => ({ c: { weekday: 3, begins: '', ends: '', subject, kind: null, room: null, teacher: null }, b, e });
const none = () => [];

describe('the Afisha line', () => {
  it('puts each event once, on its day, in time order; later ones apart', () => {
    // 8 is on now (no end: its door stays open six hours), 7 is over
    const r = build([ev(3, h(18, 0, 27)), ev(1, h(19)), ev(2, h(12)), ev(9, h(12) + 20 * 86400), ev(8, h(8)), ev(7, h(7), h(9))], none, NOW);
    expect(r.days.map((d) => d.items.map((i) => i.k === 'event' && i.e.id))).toEqual([[8, 2, 1], [3]]);
    expect(r.later.map((e) => e.id)).toEqual([9]);
    expect(r.strip).toHaveLength(14);
    expect(r.strip.filter((s) => s.n).map((s) => [s.d - dayNo(NOW), s.n])).toEqual([[0, 3], [2, 1]]);
  });

  it('weaves the day\'s classes in, names a clash and a free window', () => {
    const classes = (d: number) => (d === dayNo(NOW) ? [cls('Physics', h(11), h(12)), cls('Algebra', h(14), h(15))] : []);
    const r = build([ev(1, h(12, 30)), ev(2, h(14, 30), h(16), 'going')], classes, NOW);
    expect(r.days[0].items.map((i) => (i.k === 'event' ? `e${i.e.id}:${i.clash?.subject ?? '-'}` : i.k === 'gap' ? `gap${i.len / 60}` : i.s.c.subject)))
      .toEqual(['Physics', 'gap120', 'e1:-', 'Algebra', 'e2:Algebra']);
    expect(r.strip[0]).toMatchObject({ n: 2, mine: true });
  });

  it('keeps today while classes are left, drops a day with nothing, shows an event that began yesterday', () => {
    expect(build([], none, NOW).days).toEqual([]);
    expect(build([], () => [cls('Physics', h(11), h(12))], NOW).days).toHaveLength(1);
    const r = build([ev(1, h(9, 0, 24), h(18, 0, 26))], none, NOW);
    expect(r.days.map((d) => d.d - dayNo(NOW))).toEqual([0]);
    expect(r.days[0].items[0]).toMatchObject({ k: 'event', clash: null });
  });
});
