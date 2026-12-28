import { expect, it } from 'vitest';
import { remainingEvents } from './todayEvents';

const a = { id: 1 }, b = { id: 2 }, c = { id: 3 }, d = { id: 4 };
const slot = (e: { id: number }) => ({ key: `e${e.id}`, e });

it('omits the single upcoming event already in its dated row', () => {
  expect(remainingEvents([a], [{ items: [slot(a)] }], [], [])).toEqual([]);
});

it('omits both dated events, including a day not rendered yet', () => {
  expect(remainingEvents([a, b], [{ items: [slot(a)] }, { items: [slot(b)] }], [], [])).toEqual([]);
});

it('omits every Today card and ticket row, not just the lead', () => {
  expect(remainingEvents([a, b, c, d], [], [slot(a), { key: 'p1' }, slot(b)], [c])).toEqual([d]);
});

it('compares IDs across refreshed copies and retains the order of unlisted events', () => {
  expect(remainingEvents([d, b, a, c], [{ items: [slot({ id: 1 }), { key: 'c1' }] }], [], [{ id: 3 }])).toEqual([d, b]);
});
