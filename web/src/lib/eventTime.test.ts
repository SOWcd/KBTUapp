import { expect, it } from 'vitest';
import { endOf, isLive } from './eventTime';

it('uses the stated end or six hours from the start, with a half-open live window', () => {
  const e = { startsAt: 100, endsAt: null };
  const end = e.startsAt + 6 * 3600;
  expect(endOf(e)).toBe(end);
  expect(isLive(e, e.startsAt - 1)).toBe(false);
  expect(isLive(e, e.startsAt)).toBe(true);
  expect(isLive(e, end - 1)).toBe(true);
  expect(isLive(e, end)).toBe(false);

  const timed = { ...e, endsAt: 500 };
  expect(endOf(timed)).toBe(500);
  expect(isLive(timed, 500)).toBe(false);
});
