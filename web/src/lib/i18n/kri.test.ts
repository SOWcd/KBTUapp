import { expect, it } from 'vitest';
import { DOING, doing } from './kri';

it('never repeats a caption within a conversation until its pool is over, and names only what it was given', () => {
  for (const lang of ['ru', 'kk', 'en'] as const) for (const [step, all] of Object.entries(DOING[lang]) as [keyof typeof DOING.ru, readonly string[]][]) {
    expect(new Set(all).size).toBe(all.length);
    const used = new Set<string>(), plain = all.filter((s) => !s.includes('{x}'));
    const said = plain.map(() => doing(lang, step, undefined, used));
    expect(new Set(said).size).toBe(plain.length);
    expect(said.join()).not.toContain('{x}');
    expect(plain).toContain(doing(lang, step, undefined, used)); // starts over
  }
  expect(doing('en', 'places', '305', new Set())).toContain('305');
  expect(doing('en', 'docs', 'A very long title of a document nobody could read', new Set())).not.toContain('{x}');
});
