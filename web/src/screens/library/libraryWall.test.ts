import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiErr } from '../../lib/api/errors';

const source = readFileSync(new URL('./LibraryScreen.svelte', import.meta.url), 'utf8');
const wall = { name: 'Room', free: 2, total: 3, tables: [{ label: 'A', seats: ['free', 'free', 'taken'] }] };
function screen(read: ReturnType<typeof vi.fn>) {
  let stop!: () => void;
  const scope: any = { key: 'made-up-wall', ApiErr, libWall: read, setTimeout, clearTimeout,
    $state: (v: unknown) => v, onMount: (f: () => () => void) => { stop = f(); } };
  const script = source.slice(source.indexOf('  let wall ='), source.indexOf('</script>'));
  runInNewContext(transpileModule(script + '\nglobalThis.view = { get wall() { return wall; }, get gone() { return gone; }, get offline() { return offline; } };',
    { compilerOptions: { target: ScriptTarget.ESNext } }).outputText, scope);
  return { view: scope.view, stop: () => stop() };
}
beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });

it.each([new Error('offline'), new ApiErr('unavailable', undefined, {}, 503)])('first-load network/server failure never says the room is gone', async (error) => {
  const read = vi.fn().mockRejectedValueOnce(error).mockResolvedValue(wall), h = screen(read);
  await vi.advanceTimersByTimeAsync(0); expect(h.view.offline).toBe(true); expect(h.view.gone).toBe(false);
  await vi.advanceTimersByTimeAsync(5000); expect(h.view.wall).toEqual(wall); expect(h.view.offline).toBe(false); h.stop();
});

it('a failed poll labels the retained seats stale; 404 removes them; a later success recovers', async () => {
  const read = vi.fn().mockResolvedValueOnce(wall).mockRejectedValueOnce(new Error('offline'))
    .mockRejectedValueOnce(new ApiErr('not_found', undefined, {}, 404)).mockResolvedValue(wall);
  const h = screen(read); await vi.advanceTimersByTimeAsync(5000);
  expect(h.view.wall).toEqual(wall); expect(h.view.offline).toBe(true); expect(h.view.gone).toBe(false);
  expect(source).toContain("t(wall ? 'lib.stale' : 'common.offline')");
  await vi.advanceTimersByTimeAsync(5000); expect(h.view.wall).toBeNull(); expect(h.view.gone).toBe(true);
  await vi.advanceTimersByTimeAsync(5000); expect(h.view.wall).toEqual(wall); expect(h.view.gone).toBe(false); h.stop();
});

it('a timed-out read schedules the next poll and closing prevents a late result or another timer', async () => {
  let finish!: (r: unknown) => void;
  const read = vi.fn().mockImplementationOnce(() => new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), 4000)))
    .mockImplementation(() => new Promise((r) => { finish = r; }));
  const h = screen(read); await vi.advanceTimersByTimeAsync(4000); expect(h.view.offline).toBe(true);
  await vi.advanceTimersByTimeAsync(5000); expect(read).toHaveBeenCalledTimes(2);
  h.stop(); finish(wall); await vi.advanceTimersByTimeAsync(10000);
  expect(h.view.wall).toBeNull(); expect(read).toHaveBeenCalledTimes(2); expect(vi.getTimerCount()).toBe(0);
});
