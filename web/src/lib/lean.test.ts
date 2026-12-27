// Which phones are lean, and when their warm-ups run (lib/lean.ts).
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const load = async (nav: object) => { vi.resetModules(); vi.stubGlobal('navigator', { userAgent: '', ...nav }); return import('./lean'); };
let on: Record<string, () => void>;
beforeEach(() => { vi.useFakeTimers(); on = {}; vi.stubGlobal('addEventListener', (e: string, f: () => void) => { on[e] = f; }); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it.each([
  ['an iPhone, which tells nothing', {}, false],
  ['a mid Android', { userAgent: 'Telegram-Android/11.5.3 (Samsung SM-A356E; Android 14; SDK 34; AVERAGE)', deviceMemory: 8, connection: { effectiveType: '4g', saveData: false } }, false],
  ['one Telegram marks LOW', { userAgent: 'Telegram-Android/11.5.3 (Samsung SM-A125F; Android 11; SDK 30; LOW)' }, true],
  ['2 GB of memory', { deviceMemory: 2 }, true],
  ['Data Saver', { connection: { saveData: true, effectiveType: '4g' } }, true],
  ['a 3G network', { connection: { effectiveType: '3g' } }, true],
])('%s', async (_name, nav, want) => { expect((await load(nav)).lean()).toBe(want); });

it('leaves a normal phone its times', async () => {
  const { ahead } = await load({}), fn = vi.fn();
  ahead(fn, 1000);
  vi.advanceTimersByTime(1000);
  expect(fn).toHaveBeenCalledOnce();
});

it('waits on a lean phone for the first seconds, then for the finger to rest', async () => {
  const { ahead } = await load({ deviceMemory: 1 }), fn = vi.fn();
  ahead(fn, 1000);
  vi.advanceTimersByTime(6000); // 5 s, and a second into the rest
  on.scroll();
  vi.advanceTimersByTime(1000);
  expect(fn).not.toHaveBeenCalled();
  vi.advanceTimersByTime(500);
  expect(fn).toHaveBeenCalledOnce();
});
