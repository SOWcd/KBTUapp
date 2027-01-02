import { expect, it, vi } from 'vitest';
import type { Org } from '../api';

const org = vi.fn<(id: number) => Promise<unknown>>();
vi.mock('../api', () => ({ api: { org: (id: number) => org(id), events: async () => [], pastEvents: async () => [], posts: async () => [] }, ApiErr: class extends Error {} }));
vi.mock('./session.svelte', () => ({ session: { me: null } }));
vi.mock('./data.svelte', () => ({ data: { orgs: [] } }));
const { clubPage } = await import('./cards');
const { data } = await import('./data.svelte');
const club = (id: number, c: Partial<Org>) => { const o = { id, myRole: null, myRequest: null, round: null, ...c } as Org; data.orgs.push(o); return o; };

it('a club page asked before my own application never writes its older marks back, nor does its reopen', async () => {
  let answer!: (o: unknown) => void;
  org.mockReturnValueOnce(new Promise((r) => (answer = r)));
  const c = club(1, {});
  const kept = clubPage(1);
  c.myRequest = 'pending'; // applied while the page was on its way
  answer({ id: 1, myRole: null, myRequest: null, round: null });
  await kept.p;
  expect(c.myRequest).toBe('pending');
  await clubPage(1).p; // reopened within 10 s: the kept read, nothing written again
  expect(c.myRequest).toBe('pending');
});

it('a club page with nothing changed meanwhile brings my newer marks', async () => {
  org.mockResolvedValueOnce({ id: 2, myRole: 'member', myRequest: null, round: null });
  const c = club(2, { myRequest: 'pending' });
  await clubPage(2).p;
  expect(c).toMatchObject({ myRole: 'member', myRequest: null });
});
