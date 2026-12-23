import { afterEach, expect, it, vi } from 'vitest';
import { reloadExpiredSession } from './sessionExpiry';

afterEach(() => vi.unstubAllGlobals());

it('reloads once across page loads, marking the tab before navigation', async () => {
  const values = new Map<string, string>();
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => values.get(key),
    setItem: (key: string, value: string) => values.set(key, value),
  });
  const reload = vi.fn(() => expect(values.get('kb-expired-reloaded')).toBe('1'));
  reloadExpiredSession(false, true, reload);
  reloadExpiredSession(true, false, reload);
  expect(values.size).toBe(0);
  reloadExpiredSession(true, true, reload);
  vi.resetModules();
  const nextPage = await import('./sessionExpiry');
  nextPage.reloadExpiredSession(true, true, reload);
  expect(reload).toHaveBeenCalledTimes(1);
});

it.each(['getItem', 'setItem'])('does not reload when storage %s fails', (fails) => {
  vi.stubGlobal('sessionStorage', {
    getItem: () => { if (fails === 'getItem') throw new Error('blocked'); return null; },
    setItem: () => { throw new Error('full'); },
  });
  const reload = vi.fn();
  reloadExpiredSession(true, true, reload);
  expect(reload).not.toHaveBeenCalled();
});
