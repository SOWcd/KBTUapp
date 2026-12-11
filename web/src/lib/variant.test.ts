import { expect, it } from 'vitest';
import { parse } from './variant';

it('keeps known picks and drops the rest', () => {
  expect(parse('kri:bloom,friends:rows')).toEqual({ kri: 'bloom', friends: 'rows' });
  expect(parse('kri-bloom_friends-rows')).toEqual({ kri: 'bloom', friends: 'rows' });
  expect(parse('kri:nope,what:ever,,friends')).toEqual({});
  expect(parse('')).toEqual({});
});
