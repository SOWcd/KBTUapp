import { expect, it, vi } from 'vitest';

vi.mock('../../lib/i18n/index.svelte', () => ({ t: (k: string) => k }));
vi.mock('../../lib/i18n/club', () => ({ cw: (k: string) => k }));
vi.mock('../../lib/tg', () => ({ haptic: { select: () => {} } }));
import { badLink, missing } from './Answers.svelte';

// the same links casting.check_answers takes and refuses: a refused one never reaches the server
it('a link answer is checked as the server checks it', () => {
  const q = { id: 1, kind: 'link' as const, text: 'Portfolio', options: null, required: false, tagId: null };
  const bad = (a: string) => badLink(q, { 1: a });
  for (const ok of ['behance.net/me', '\u0441\u0430\u0439\u0442.\u0440\u0444', ' x.io ', '']) expect(bad(ok), ok).toBe(false);
  for (const no of ['@handle', 'behance', 'https://', 'a .com', 'https://github.com/a b']) expect(bad(no), no).toBe(true);
  expect(missing(q, { 1: '@handle' })).toBe(true); // not sendable, though optional
  expect(missing(q, {})).toBe(false);
});
