import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it } from 'vitest';

// The sheet's own draft check, run alone: a kept draft comes back only onto the same questions, and until then nothing is written over it
const source = readFileSync(new URL('./JoinApply.svelte', import.meta.url), 'utf8');
const code = transpileModule(source.slice(source.indexOf('  onMount(() => {'), source.indexOf('  const hasAnswers')), { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
const qs = [{ text: 'Why us?' }, { text: 'When are you free?' }];

async function open(fresh: () => Promise<unknown>) {
  const ctx = { org: 1, o: { joinQuestions: qs }, answers: { '1': 'Tuesdays' } as Record<string, string>, checkedDraft: false,
    first: { questions: JSON.stringify(qs), answers: { '0': 'My essay', '1': 'Mondays' } },
    api: { org: fresh }, onMount: (f: () => void) => f() };
  runInNewContext(code, ctx);
  await new Promise((r) => setTimeout(r));
  return ctx;
}

it('restores a draft onto the same questions, keeping what was typed meanwhile', async () => {
  const h = await open(() => Promise.resolve({ recruiting: true, myRole: null, myRequest: null, joinQuestions: qs }));
  expect(h.answers).toEqual({ '0': 'My essay', '1': 'Tuesdays' });
  expect(h.checkedDraft).toBe(true);
});

it.each([
  ['changed questions', () => Promise.resolve({ recruiting: true, myRole: null, myRequest: null, joinQuestions: [{ text: 'Something else' }] })],
  ['offline', () => Promise.reject(new Error('offline'))],
])('%s: nothing restored and the stored draft never written over', async (_, fresh) => {
  const h = await open(fresh);
  expect(h.answers).toEqual({ '1': 'Tuesdays' });
  expect(h.checkedDraft).toBe(false); // the draft.track effect runs only once checked
});
