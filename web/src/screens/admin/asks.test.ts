import { describe, expect, it } from 'vitest';
import { noWayBack, stepsDown } from './asks';

describe('staff taps that ask first', () => {
  it('a take-down with no Undo asks; one Done can undo does not', () => {
    expect(noWayBack({ target: 'ask' })).toBe(true);
    expect(noWayBack({ target: 'tgc' })).toBe(true);
    expect(noWayBack({ target: 'tgc', removed: true })).toBe(false);
    for (const target of ['comment', 'post', 'event', 'user', 'photo', 'fpost']) expect(noWayBack({ target })).toBe(false);
  });
  it('a new President asks only when someone else is President now', () => {
    const team = [{ id: 1, role: 'president' }, { id: 2, role: 'vice' }];
    expect(stepsDown(team, 'president', 2)).toBe(true);
    expect(stepsDown(team, 'president', null)).toBe(true);
    expect(stepsDown(team, 'president', 1)).toBe(false);
    expect(stepsDown(team, 'vice', 2)).toBe(false);
    expect(stepsDown([{ id: 2, role: 'vice' }], 'president', 2)).toBe(false);
  });
});
