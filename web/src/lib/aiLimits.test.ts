import { expect, test } from 'vitest';
import { resetIn, spentWeek } from './aiLimits';

const now = Math.floor(Date.parse('2026-11-29T12:00:00Z') / 1000);

test('the time to a reset: none once it is past, none for a missing or unreadable one', () => {
  expect(resetIn({ pct: 40, reset: '2026-11-29T13:30:00Z' }, now)).toBe(5400);
  expect(resetIn({ pct: 40, reset: '2026-11-29T18:30:00+05:00' }, now)).toBe(5400); // another zone, the same moment
  expect(resetIn({ pct: 40, reset: '2026-11-29T11:00:00Z' }, now)).toBeNull();      // already past: not "0 min" forever
  expect(resetIn({ pct: 40, reset: '2026-11-29T12:00:00Z' }, now)).toBeNull();
  expect(resetIn({ pct: 40, reset: 'soon' }, now)).toBeNull();                       // not "NaN min"
  expect(resetIn({ pct: 40, reset: null }, now)).toBeNull();
  expect(resetIn(null, now)).toBeNull();
});

test('a spent week greys out only until its reset', () => {
  expect(spentWeek({ pct: 100, reset: '2026-12-01T00:00:00Z' }, now)).toBe(true);
  expect(spentWeek({ pct: 104, reset: null }, now)).toBe(true);                      // spent, reset unknown
  expect(spentWeek({ pct: 100, reset: '2026-11-29T06:00:00Z' }, now)).toBe(false);   // the week has started over
  expect(spentWeek({ pct: 99, reset: '2026-12-01T00:00:00Z' }, now)).toBe(false);
  expect(spentWeek(null, now)).toBe(false);
});
