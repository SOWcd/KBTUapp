import { expect, it, vi } from 'vitest';
import { at } from '../../lib/time';
import { roomLine } from './freeRooms';

vi.mock('../../lib/i18n/index.svelte', () => ({ t: (key: string) => key }));

it('says nothing of a room while the building is shut', () => {
  const week = { '305': { '1': [9] } }, line = (h: number) => roomLine('305', week, at(2026, 10, 16, h)); // a Monday
  expect([line(2), line(23)]).toEqual(['', '']);
  expect(line(7)).toContain('map.freeUntil');
  expect(line(9)).toContain('map.busyUntil');
});
