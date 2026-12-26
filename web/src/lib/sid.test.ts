import { expect, it } from 'vitest';
import { SID, sidFlaw } from './sid';

it('says what is wrong with a student ID while it is typed', () => {
  const now = (s: string) => sidFlaw(s, 27, false);
  expect(['', '2', '26', '26b', '26B0', '26B031234', '26MD1234', ' 26b031234 '].map(now)).toEqual(Array(8).fill(null));
  expect(['26\u0412031234', '26\u0432'].map(now)).toEqual(['cyr', 'cyr']); // a Cyrillic letter that looks like B
  expect(['B26031234', '260', '2B', '26ABC1', '26B03-1'].map(now)).toEqual(Array(5).fill('shape'));
  expect(['28', '28B031234'].map(now)).toEqual(['year', 'year']);
  expect(now('26B03123456')).toBe('long');
});

it('a number that stops early is short only once the field is left, and a good one never', () => {
  expect(['26', '26B0312', '26MD123'].map((s) => sidFlaw(s, 27, true))).toEqual(['short', 'short', 'short']);
  for (const s of ['26B031234', '26B03123', '26MD1234']) { expect(SID.test(s)).toBe(true); expect(sidFlaw(s, 27, true)).toBeNull(); }
});
