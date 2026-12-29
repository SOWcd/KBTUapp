import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it } from 'vitest';
const source = readFileSync(new URL('./AwardPane.svelte', import.meta.url), 'utf8');
const predicate = source.match(/const liveLink = (.*);/)![1];
const code = transpileModule(`globalThis.liveLink = ${predicate};`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
it('keeps a consumed link exhausted after its grants are taken back', () => {
  const ctx = { nowTs: () => 100, liveLink: (_link: object) => true };
  runInNewContext(code, ctx);
  expect(ctx.liveLink({ until: 200, used: 1, max: 1, people: [] })).toBe(false);
  expect(ctx.liveLink({ until: 200, used: 1, max: 2, people: [] })).toBe(true);
  expect(source).toContain("sw('aw.used', { n: l.used, max: l.max })");
});
