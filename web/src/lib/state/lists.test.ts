import { expect, it, vi } from 'vitest';

const { person, data } = vi.hoisted(() => ({ person: vi.fn(), data: { myCard: null as object | null } }));
vi.mock('../api', () => ({ api: { person }, ApiErr: class extends Error {} }));
vi.mock('./ui.svelte', () => ({ close: vi.fn(), overlays: [] }));
vi.mock('./session.svelte', () => ({ loadMe: vi.fn(), session: { me: { id: 1, student: {} } } }));
vi.mock('./cards', () => ({ people: new Map() }));
vi.mock('./data.svelte', () => ({
  data, warm: vi.fn(), quiet: vi.fn(),
  joinable: (run: (latest: () => boolean) => Promise<void>) => { // as data.svelte's: the newest load is the last one begun
    let flight: Promise<void> | null = null;
    return () => { const p: Promise<void> = run(() => flight === p); flight = p; return p; };
  },
}));
import { loadMyCard } from './lists';

it('a slow read begun before an edit never puts the old card back', async () => {
  let old!: (card: object) => void;
  person.mockReturnValueOnce(new Promise((done) => { old = done; })).mockResolvedValueOnce({ nick: 'new' });
  const before = loadMyCard();
  await loadMyCard();
  old({ nick: 'old' });
  await before;
  expect(data.myCard).toEqual({ nick: 'new' });
});
