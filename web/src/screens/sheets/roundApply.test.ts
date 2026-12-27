import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it } from 'vitest';
const source = readFileSync(new URL('./RoundApply.svelte', import.meta.url), 'utf8');
const load = source.slice(source.indexOf('  async function loadRound()'), source.indexOf('  onMount('));
const code = transpileModule(`${load}\nglobalThis.loadRound = loadRound;`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
it.each([{ ids: [2] }, { ids: [] }, { ids: [2, 3] }])('reconciles an existing application with current departments $ids', async ({ ids }) => {
  const ctx = { load: async () => {}, round: { status: 'ready' },
    r: { mine: { departments: [1, 2], answers: { '5': 'My answer' } }, departments: ids.map((tagId) => ({ tagId })), picks: 1 },
    picks: [] as number[], answers: {}, sent: false, saved: '', snap: 'saved', loadRound: async () => {} };
  runInNewContext(code, ctx);
  await ctx.loadRound();
  expect(ctx.picks).toEqual(ids.length ? [2] : []);
  expect(ctx.answers).toEqual({ '5': 'My answer' });
  expect(ctx.sent).toBe(true);
});
