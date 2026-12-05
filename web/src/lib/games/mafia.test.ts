import { expect, it } from 'vitest';
import { deal, maxMafia, verdict, type MafiaRole } from './mafia';

it('deals every player one role, never more mafia than the table allows', () => {
  for (let n = 4; n <= 16; n++) {
    const roles = deal(n, 9, true, true);
    expect(roles).toHaveLength(n);
    expect(roles.filter((r) => r === 'mafia')).toHaveLength(maxMafia(n));
    expect(roles.filter((r) => r === 'doctor')).toHaveLength(1);
    expect(roles.filter((r) => r === 'detective')).toHaveLength(1);
    expect(roles.filter((r) => r === 'mafia').length * 2).toBeLessThan(n);
  }
  expect(deal(6, 1, false, false).filter((r) => r === 'citizen')).toHaveLength(5);
});

it('ends the game for the city with no mafia left, for the mafia at parity', () => {
  const roles: MafiaRole[] = ['mafia', 'citizen', 'doctor', 'citizen', 'mafia'];
  expect(verdict(roles, [])).toBeNull();
  expect(verdict(roles, [true, false, false, false, true])).toBe('city');
  expect(verdict(roles, [false, true, false, false, false])).toBe('mafia'); // two against two
});
