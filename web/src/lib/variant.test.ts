import { expect, it } from 'vitest';
import { parse } from './variant';

it('keeps known picks and drops the rest', () => {
  expect(parse('set:hub,friends:rows')).toEqual({ set: 'hub', friends: 'rows' });
  expect(parse('set-hub_friends-rows')).toEqual({ set: 'hub', friends: 'rows' });
  expect(parse('set:nope,what:ever,,friends')).toEqual({});
  expect(parse('')).toEqual({});
});
