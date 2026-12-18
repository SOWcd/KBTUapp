import { expect, test } from 'vitest';
import { ageOn, isoDate, maskDate } from './birthday';

test('digits become a date as they are typed', () => {
  expect(maskDate('1')).toBe('1');
  expect(maskDate('141')).toBe('14.1');
  expect(maskDate('14122008')).toBe('14.12.2008');
  expect(maskDate('14.12.20089')).toBe('14.12.2008');
  expect(maskDate('5')).toBe('05');
  expect(maskDate('532005')).toBe('05.03.2005');
  expect(maskDate('14.')).toBe('14');
  expect(maskDate('')).toBe('');
  expect(maskDate('01.1')).toBe('01.1');
  expect(maskDate('1.5.2005')).toBe('01.05.2005');
  expect(maskDate('1.12.2008')).toBe('01.12.2008'); // a digit deleted from the day never shifts the month
  expect(maskDate('2008-12-14')).toBe('14.12.2008');
});

test('only a whole, real date is a date', () => {
  expect(isoDate('14.12.2008')).toBe('2008-12-14');
  expect(isoDate('29.02.2008')).toBe('2008-02-29');
  expect(isoDate('29.02.2007')).toBeNull();
  expect(isoDate('31.04.2008')).toBeNull();
  expect(isoDate('14.13.2008')).toBeNull();
  expect(isoDate('00.12.2008')).toBeNull();
  expect(isoDate('14.12.200')).toBeNull();
});

test('age counts the birthday itself', () => {
  expect(ageOn('2008-12-14', '2026-12-13')).toBe(17);
  expect(ageOn('2008-12-14', '2026-12-14')).toBe(18);
});
