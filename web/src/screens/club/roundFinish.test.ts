import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';
const source = readFileSync(new URL('./RoundBoard.svelte', import.meta.url), 'utf8');
const finish = source.slice(source.indexOf('  async function finish()'), source.indexOf('  // the stages row'));
const code = transpileModule(`${finish}\nglobalThis.finish = finish;`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
it('counts decisions not sent yet after refreshing before Finish', async () => {
  const ask = vi.fn().mockResolvedValue(false);
  const ctx = { r: { id: 1 }, busy: false, apps: [] as { sent: boolean; stage: string }[],
    get fresh() { return this.apps.filter((a) => !a.sent && ['yes', 'no'].includes(a.stage)); },
    get waiting() { return this.apps.filter((a) => !a.sent && !['yes', 'no'].includes(a.stage)).length; },
    api: { roundApps: vi.fn().mockResolvedValue([{ sent: false, stage: 'yes' }, { sent: false, stage: 'no' }]), sendRound: vi.fn() },
    cw: (key: string, args?: object) => key + (args ? JSON.stringify(args) : ''), t: (key: string) => key, sheets: { ask }, finish: async () => {} };
  runInNewContext(code, ctx);
  await ctx.finish();
  expect(ask.mock.calls[0][0].text).toBe('cast.finishUnsent{"yes":1,"no":1}');
  expect(ctx.api.sendRound).not.toHaveBeenCalled();
});
