import { expect, it } from 'vitest';
import { badLink, missing } from './answerCheck';

// the same links casting.check_answers takes and refuses: a refused one never reaches the server
it('a link answer is checked as the server checks it', () => {
  const q = { id: 1, kind: 'link' as const, text: 'Portfolio', options: null, required: false, tagId: null };
  const bad = (a: string) => badLink(q, { 1: a });
  for (const ok of ['behance.net/me', '\u0441\u0430\u0439\u0442.\u0440\u0444', ' x.io ', '']) expect(bad(ok), ok).toBe(false);
  for (const no of ['@handle', 'behance', 'https://', 'a .com', 'https://github.com/a b']) expect(bad(no), no).toBe(true);
  expect(missing(q, { 1: '@handle' })).toBe(true); // not sendable, though optional
  expect(missing(q, {})).toBe(false);
});
