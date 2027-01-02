import { expect, it } from 'vitest';
import { badLink, missing } from './answerCheck';

// the same links casting.check_answers takes and refuses: a refused one never reaches the server
it('a link answer is checked as the server checks it', () => {
  const q = { id: 1, kind: 'link' as const, text: 'Portfolio', options: null, required: false, tagId: null };
  const bad = (a: string) => badLink(q, { 1: a });
  for (const ok of ['behance.net/me', '\u0441\u0430\u0439\u0442.\u0440\u0444', ' x.io ', '']) expect(bad(ok), ok).toBe(false);
  for (const no of ['@handle', 'behance', 'https://', 'a .com', 'https://github.com/a b']) expect(bad(no), no).toBe(true);
  // Python's \w has no combining marks and its whitespace is not JS's (U+0085 is one, U+FEFF is not): the same verdict both ways
  for (const [a, no] of [['cafe\u0301.kz', true], ['caf\u00e9.kz', false], ['https://x.kz/a\u0085b', true], ['https://x.kz/a\ufeffb', false], ['\ufeffx.kz', true], ['x.kz/\u001cb', true], ['\u00a0x.kz\u3000', false]] as const)
    expect(bad(a), JSON.stringify(a)).toBe(no);
  expect(missing(q, { 1: '@handle' })).toBe(true); // not sendable, though optional
  expect(missing(q, {})).toBe(false);
});
