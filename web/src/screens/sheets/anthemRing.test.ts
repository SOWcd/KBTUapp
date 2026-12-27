import { expect, it } from 'vitest';
import { moodAt, SUNG_TO } from './anthemRing';
import { SUNG } from '../../lib/i18n/anthem';

it('the ring folds in a chorus and beats with each word, and rests in the music', () => {
  const chorus = SUNG[8].t!, verse = SUNG[1].t!;
  expect(moodAt(0)).toEqual({ chorus: 0, beat: 0 });
  expect(moodAt(chorus + 5).chorus).toBe(1);
  expect(moodAt(verse + 1).chorus).toBe(0);
  expect(moodAt(verse + 0.12).beat).toBeCloseTo(1);
  expect(moodAt(SUNG_TO + 5)).toEqual({ chorus: 0, beat: 0 });
});
