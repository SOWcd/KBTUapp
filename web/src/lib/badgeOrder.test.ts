import { beforeEach, expect, test, vi } from 'vitest';
import type { Membership } from './api';
import { badgeOrder, noteUsed, used } from './badgeOrder';

const m = (id: number, role: Membership['role']) => ({ org: { id }, role }) as Membership;
const ids = (list: Membership[]) => list.map((x) => x.org.id);

beforeEach(() => {
  const kept = new Map<string, string>();
  vi.stubGlobal('localStorage', { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) });
});

test('the president\'s badge is first, of several the last used, then the others by role', () => {
  const mine = [m(1, 'member'), m(2, 'president'), m(3, 'vice'), m(4, 'president'), m(5, 'member')];
  expect(ids(badgeOrder(mine, []))).toEqual([2, 4, 3, 1, 5]);
  noteUsed(4); noteUsed(5); // a member's club opened last never goes over the president's
  expect(used()).toEqual([5, 4]);
  expect(ids(badgeOrder(mine, used()))).toEqual([4, 2, 3, 5, 1]);
});

test('in no club there is no badge, whatever was opened before', () => {
  noteUsed(7);
  expect(badgeOrder([], used())).toEqual([]);
});

test('a broken memory is no memory', () => {
  localStorage.setItem('kbtu.clubs.used', '{');
  expect(used()).toEqual([]);
});
