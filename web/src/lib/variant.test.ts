import { expect, it } from 'vitest';
import { parse } from './variant';

it('keeps known picks and drops the rest', () => {
  expect(parse('kri:lift,friends:rows')).toEqual({ kri: 'lift', friends: 'rows' });
  expect(parse('kri-lift_friends-rows')).toEqual({ kri: 'lift', friends: 'rows' });
  expect(parse('kri:nope,what:ever,,friends')).toEqual({});
  expect(parse('')).toEqual({});
});
