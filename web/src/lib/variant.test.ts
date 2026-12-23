import { expect, it } from 'vitest';
import { parse } from './variant';

it('keeps known picks and drops the rest', () => {
  expect(parse('soon:clean,filter:menu')).toEqual({ soon: 'clean', filter: 'menu' });
  expect(parse('soon-clean_filter-menu')).toEqual({ soon: 'clean', filter: 'menu' });
  expect(parse('soon:nope,what:ever,,filter')).toEqual({});
  expect(parse('')).toEqual({});
});
