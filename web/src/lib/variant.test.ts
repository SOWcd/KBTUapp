import { expect, it } from 'vitest';
import { parse } from './variant';

it('keeps known picks and drops the rest', () => {
  expect(parse('kri:lift,filter:menu')).toEqual({ kri: 'lift', filter: 'menu' });
  expect(parse('kri-lift_filter-menu')).toEqual({ kri: 'lift', filter: 'menu' });
  expect(parse('kri:nope,what:ever,,filter')).toEqual({});
  expect(parse('')).toEqual({});
});
