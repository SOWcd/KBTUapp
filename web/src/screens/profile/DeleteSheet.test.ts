import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';

it('cannot delete until the preview succeeds, including after failure and retry', async () => {
  const source = readFileSync(new URL('./DeleteSheet.svelte', import.meta.url), 'utf8');
  const flow = source.slice(source.indexOf('  let busy'), source.indexOf('</script>'));
  let fail!: (e: Error) => void;
  const h = {
    api: { deleteInfo: vi.fn(() => new Promise<{ photos: number; paid: boolean }>((_, no) => { fail = no; })), deleteMe: vi.fn(async () => ({ deleteAt: 123 })) },
    session: { me: { memberships: [] } }, lost: { awards: 0, tickets: 0, clubs: 0 },
    $state: <T>(v: T) => v, $derived: <T>(v: T) => v, t: (k: string) => k, tn: (k: string) => k,
    haptic: { warn: vi.fn(), error: vi.fn() }, close: vi.fn(), say: vi.fn(), forgetRecovery: vi.fn(), dayMonth: String, overlay: { id: 1 },
    submit: (): Promise<void> => Promise.resolve(), preview: (): Promise<void> => Promise.resolve(),
    choosePhotos: () => {},
  };
  runInNewContext(transpileModule(flow + '\nglobalThis.submit = submit; globalThis.preview = preview; globalThis.choosePhotos = () => { photos = true; };', { compilerOptions: { target: ScriptTarget.ESNext } }).outputText, h);
  await h.submit();
  expect(h.api.deleteMe).not.toHaveBeenCalled();
  fail(new Error('offline'));
  await Promise.resolve(); await Promise.resolve();
  await h.submit();
  expect(h.api.deleteMe).not.toHaveBeenCalled();
  h.api.deleteInfo.mockResolvedValueOnce({ photos: 2, paid: true });
  await h.preview();
  h.choosePhotos();
  await h.submit();
  expect(h.api.deleteMe).toHaveBeenCalledExactlyOnceWith(true, undefined);
  expect(source).toContain('disabled={!info}');
  expect(source).toContain('onretry={preview}');
});
