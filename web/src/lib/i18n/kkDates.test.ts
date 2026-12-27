import { expect, test } from 'vitest';
import { kazakh } from './kkDates';

// Node has the Kazakh data desktop Chrome lacks: what we write there must be what it would have written
const plain = (s: string) => s.replace(/\s+/g, ' ');
const SHAPES: Intl.DateTimeFormatOptions[] = [
  { day: 'numeric', month: 'long' }, { day: 'numeric', month: 'short' }, { month: 'long' }, { month: 'short' },
  { month: 'short', year: 'numeric' }, { month: 'long', year: 'numeric' }, { weekday: 'short' }, { weekday: 'long' },
  { weekday: 'short', day: 'numeric', month: 'short' }, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' },
];

test('every date the app writes in Kazakh reads as a full browser writes it', () => {
  for (const shape of SHAPES) {
    const o = { ...shape, timeZone: 'UTC' }, native = new Intl.DateTimeFormat('kk', o), ours = kazakh(o);
    for (let m = 0; m < 12; m++) for (let d = 1; d < 8; d++) {
      const at = new Date(Date.UTC(2026, m, d));
      expect(ours.format(at)).toBe(plain(native.format(at)));
    }
  }
});

test('ranges: one month, two months, one day', () => {
  for (const month of ['long', 'short'] as const) {
    const o = { day: 'numeric', month, timeZone: 'UTC' } as const, native = new Intl.DateTimeFormat('kk', o), ours = kazakh(o);
    for (const [a, b] of [['2026-10-12', '2026-10-24'], ['2026-08-31', '2026-09-04'], ['2026-03-14', '2026-03-14'], ['2026-12-28', '2027-01-04']]) {
      const from = new Date(a), to = new Date(b);
      if (a.slice(0, 4) === b.slice(0, 4)) expect(ours.formatRange(from, to)).toBe(plain(native.formatRange(from, to)));
      else expect(ours.formatRange(from, to)).toBe(`${ours.format(from)} – ${ours.format(to)}`);
    }
  }
});
