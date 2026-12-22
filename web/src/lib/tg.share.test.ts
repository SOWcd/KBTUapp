import { afterEach, expect, it, vi } from 'vitest';

afterEach(() => { vi.unstubAllGlobals(); vi.resetModules(); });

it('a share Telegram refuses at once ends (false) and drops its failure listener', async () => {
  const offEvent = vi.fn();
  const WebApp = {
    initData: 'x', platform: 'ios', isVersionAtLeast: () => true, onEvent: vi.fn(), offEvent,
    shareMessage: () => { throw new Error('WebAppShareMessageOpened'); },
  };
  vi.stubGlobal('window', { Telegram: { WebApp } });
  vi.stubGlobal('location', { search: '' });
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ id: 'prepared' }) })));
  const { shareCard } = await import('./tg');
  await expect(shareCard({ kind: 'event' })).resolves.toBe(false);
  expect(offEvent).toHaveBeenCalledWith('shareMessageFailed', expect.any(Function));
});
