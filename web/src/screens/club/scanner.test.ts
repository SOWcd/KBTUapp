import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';

const source = readFileSync(new URL('./Scanner.svelte', import.meta.url), 'utf8');
const check = source.slice(source.indexOf('  async function check('), source.indexOf('  const scan ='));
const code = transpileModule(`${check}\nglobalThis.check = check;`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
const person = { id: 10, name: 'Test Guest' };
function context(result: object) {
  return { busy: false, agePending: false, telegramAppParam: () => null, shown: '', res: null, seq: 0, admit: null,
    api: { checkin: vi.fn().mockResolvedValue(result) }, id: 1, count: null, haptic: { ok: vi.fn(), error: vi.fn() },
    code: '', camera: true, live: 'failed', setTimeout: vi.fn(), gone: false, scan: vi.fn(),
    people: [{ person, checkedInAt: null as number | null, manual: true }], check: async (_raw: string) => {} };
}
it.each([true, false, null])('requires the ID check from the reply, including adult=%s', async (adult) => {
  const res = { result: 'ok', person, came: 1, going: 1, at: 42, adult };
  const ctx = context(res);
  runInNewContext(code, ctx);
  await ctx.check('K7M2');
  expect(ctx.setTimeout).not.toHaveBeenCalled();
  const pending = source.match(/const agePending = \$derived\((.*)\);/)![1];
  expect(runInNewContext(pending, { res, e: { ageCheck: false } })).toBe(true);
  expect(source).toContain('{#if agePending}');
});
it('still advances automatically when the server does not require an ID check', async () => {
  const ctx = context({ result: 'ok', person, came: 1, going: 1, at: 42 });
  runInNewContext(code, ctx);
  await ctx.check('K7M2');
  expect(ctx.setTimeout).toHaveBeenCalledOnce();
});

it.each(['ok', 'already'])('updates the roster after QR admission: %s', async (result) => {
  const ctx = context({ result, person, came: 1, going: 1, at: 42, adult: false });
  runInNewContext(code, ctx);
  await ctx.check('K7M2');
  expect(ctx.people[0]).toMatchObject({ checkedInAt: 42, manual: false });
});
