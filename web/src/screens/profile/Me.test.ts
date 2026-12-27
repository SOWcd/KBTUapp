import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';

it.each([false, true])('restarts recovery only after cancelling deletion (failure: %s)', async (fails) => {
  const source = readFileSync(new URL('./Me.svelte', import.meta.url), 'utf8');
  const flow = source.slice(source.indexOf('  async function keepAccount'), source.indexOf('</script>'));
  const h = {
    api: { keepMe: vi.fn(async () => { if (fails) throw new Error('offline'); return {}; }) },
    location: { reload: vi.fn() }, session: { me: {} },
    haptic: { ok: vi.fn(), error: vi.fn() }, say: vi.fn(), t: (k: string) => k,
    setTimeout: (f: () => void) => f(),
    run: (): Promise<void> => Promise.resolve(),
  };
  runInNewContext(transpileModule(flow + '\nglobalThis.run = keepAccount;', { compilerOptions: { target: ScriptTarget.ESNext } }).outputText, h);
  await h.run();
  expect(h.location.reload).toHaveBeenCalledTimes(fails ? 0 : 1);
  expect(h.say).toHaveBeenCalledWith(...(fails ? ['common.error', 'warning_3d'] : ['del.kept', 'raising_hands_3d_default']));
  expect(h.haptic.error).toHaveBeenCalledTimes(fails ? 1 : 0);
});
