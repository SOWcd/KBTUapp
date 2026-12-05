import { expect, it } from 'vitest';
import { shuffled, winner } from './alias';
import { ALIAS_WORDS } from '../i18n/aliasWords';

it('names a winner only after a full circle, with one team alone at the top past the goal', () => {
  expect(winner([30, 12], 0, 30)).toBeNull(); // the second team still has its turn
  expect(winner([30, 12], 1, 30)).toBe(0);
  expect(winner([30, 31], 1, 30)).toBe(1);
  expect(winner([31, 31], 1, 30)).toBeNull(); // a tie: one more circle
  expect(winner([10, 29, 3], 2, 30)).toBeNull();
});

it('shuffles without losing a card, and every language has a deck with no repeats', () => {
  expect(shuffled([1, 2, 3, 4, 5]).sort()).toEqual([1, 2, 3, 4, 5]);
  for (const list of Object.values(ALIAS_WORDS)) {
    const words = list.split(',');
    expect(words.length).toBeGreaterThan(120);
    expect(new Set(words).size).toBe(words.length);
    expect(words.every((w) => w.trim() === w && w.length > 1)).toBe(true);
  }
});
