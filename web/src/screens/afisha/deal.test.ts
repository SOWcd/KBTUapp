import { expect, test } from 'vitest';
import type { Org } from '../../lib/api';
import { hand, rank } from './deal';

const org = (id: number, x: Partial<Org> = {}): Org => ({ id, kind: 'club', name: `c${id}`, friendsN: 0, friends: [], rank: 0, upcoming: 0, quiet: false,
  recruiting: false, myRequest: null, subscribed: false, myRole: null, category: null, ...x }) as Org;

test('the hand: mine and passed ones are out, the strongest reason leads, three at a time and around', () => {
  const orgs = [org(1, { rank: 5 }), org(2, { category: 'it' }), org(3, { friendsN: 2 }), org(4, { myRole: 'member' }), org(5, { subscribed: true }),
    org(6, { round: { id: 1, closesAt: 1000 + 86400, applied: false } }), org(7, { kind: 'school' }), org(8, { category: 'it', friendsN: 1 }), org(9)];
  const all = rank(orgs, new Set(['it']), new Set([9]), [], 1000);
  expect(all.map((d) => d.o.id)).toEqual([8, 6, 2, 3, 1]);
  expect(all.map((d) => d.why)).toEqual(['like', 'due', 'like', 'friends', 'loved']);
  expect(rank(orgs, new Set(), new Set(), [], 1000, new Set([1]))[1]).toMatchObject({ o: { id: 1 }, why: 'cast' });
  expect(hand(all, 0).map((d) => d.o.id)).toEqual([8, 6, 2]);
  expect(hand(all, 1).map((d) => d.o.id)).toEqual([3, 1, 8]);
  expect(hand(all.slice(0, 2), 4)).toHaveLength(2);
});
