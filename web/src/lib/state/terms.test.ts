import { expect, it, vi } from 'vitest';

const { me, acceptTerms, ask, tg } = vi.hoisted(() => ({ me: vi.fn(), acceptTerms: vi.fn(), ask: vi.fn(), tg: { initData: '', user: { id: 17 } } }));
vi.mock('../api', () => ({ api: { me, acceptTerms }, ApiErr: class extends Error {} }));
vi.mock('../tg', () => ({ tg, haptic: { error: vi.fn() } }));
vi.mock('./cache', () => ({ clearCache: vi.fn() }));
vi.mock('./sheets', () => ({ sheets: { ask } }));
vi.mock('./ui.svelte', () => ({ say: vi.fn() }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k, i18n: { lang: 'en' } }));

it('one question for two taps, and a /me asked before the yes does not bring it back', async () => {
  vi.stubGlobal('location', { origin: 'https://kbtu.sow.kz' });
  const { loadMe, session } = await import('./session.svelte');
  const { withTerms } = await import('./terms');
  const mine = { id: 7, tg: { id: 17 }, settings: {}, terms: true };
  me.mockResolvedValue(mine);
  await loadMe();
  expect(session.terms).toBe(true);
  const go = vi.fn();
  let yes = (_: boolean) => {};
  ask.mockReturnValueOnce(new Promise<boolean>((ok) => { yes = ok; }));
  withTerms(go); withTerms(go);
  yes(true);
  await vi.waitFor(() => expect(go).toHaveBeenCalledTimes(2));
  expect(ask).toHaveBeenCalledOnce();
  expect(acceptTerms).toHaveBeenCalledOnce();
  await loadMe(); // sent before the yes was saved
  expect(session.terms).toBe(false);
});
