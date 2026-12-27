import { beforeEach, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => {
  // the module listens for the session's end at import: a window that can hear it
  const bus = new EventTarget();
  Object.assign(globalThis, { window: globalThis, addEventListener: bus.addEventListener.bind(bus), dispatchEvent: bus.dispatchEvent.bind(bus) });
  return { store: new Map<string, string>(), offerable: true, offer: vi.fn(), session: { me: { demo: false } as object | null, revoked: false, banned: false } };
});
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k }));
vi.mock('./session.svelte', () => ({ session: h.session }));
vi.mock('./ui.svelte', () => ({ moment: (f: () => unknown) => f() }));
vi.mock('../webpush.svelte', () => ({ pushOfferable: () => h.offerable, offerWebPush: h.offer }));

import { webPushHint } from './pushHint';

beforeEach(() => {
  h.store.clear(); h.offerable = true; h.offer.mockReset();
  h.offer.mockImplementation((_title: string, shown: () => void) => { shown(); return Promise.resolve(false); });
  vi.stubGlobal('localStorage', { getItem: (k: string) => h.store.get(k) ?? null, setItem: (k: string, v: string) => h.store.set(k, v), removeItem: (k: string) => h.store.delete(k) });
});

it.each(['kb:signedOut', 'kb:web-session-ended'])('"Not now" holds for the sign-in, the next one (after %s) is asked again', (end) => {
  webPushHint();
  webPushHint(); // a later launch of the same sign-in
  expect(h.offer).toHaveBeenCalledTimes(1);
  dispatchEvent(new Event(end));
  webPushHint();
  expect(h.offer).toHaveBeenCalledTimes(2);
});

it('never asked when push is on or the system refused it', () => {
  h.offerable = false;
  webPushHint();
  dispatchEvent(new Event('kb:signedOut'));
  webPushHint();
  expect(h.offer).not.toHaveBeenCalled();
});
