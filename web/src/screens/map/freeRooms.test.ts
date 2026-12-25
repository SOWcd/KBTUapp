import { expect, it, vi } from 'vitest';
import { at } from '../../lib/time';
import { freeTints, roomLine } from './freeRooms';

vi.mock('../../lib/i18n/index.svelte', () => ({ t: (key: string) => key }));

it('says nothing of a room while the building is shut', () => {
  const week = { '305': { '1': [9] } }, line = (h: number) => roomLine('305', week, at(2026, 10, 16, h)); // a Monday
  expect([line(2), line(23), roomLine('305', week, at(2026, 10, 15, 12))]).toEqual(['', '', '']); // night, and a Sunday
  expect(line(7)).toContain('map.freeUntil');
  expect(line(9)).toContain('map.busyUntil');
  const tints = (d: number, h: number) => freeTints({ '305': [[0.5, 0.5]] }, week, at(2026, 10, d, h));
  expect([tints(16, 23), tints(15, 12)]).toEqual([[], []]); // nor is it green
  expect(tints(16, 10)).toEqual([{ r: '305', u: 0.5, v: 0.5, free: true }]);
});
