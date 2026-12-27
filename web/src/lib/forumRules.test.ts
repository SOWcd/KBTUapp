// The app's as-you-type rules agree with the server's on every shared case (server/tests/fchannel_rules.json).
import { expect, it } from 'vitest';
import { brokenAll } from './forumRules';
import rules from '../../../server/tests/fchannel_rules.json';

it.each(rules.cases as [string, string | null][])('%j is %s', (text, kind) => {
  expect(brokenAll(text)[0] ?? null).toBe(kind);
});
