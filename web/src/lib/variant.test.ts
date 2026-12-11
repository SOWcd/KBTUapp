import { expect, it } from 'vitest';
import { parse } from './variant';

it('keeps known picks and drops the rest', () => {
  expect(parse('kri:bloom,friends:rows')).toEqual({ kri: 'bloom', friends: 'rows' });
  expect(parse('kri-bloom_settings-cards')).toEqual({ kri: 'bloom', settings: 'cards' });
  expect(parse('kri:nope,what:ever,,settings')).toEqual({});
  expect(parse('')).toEqual({});
});
