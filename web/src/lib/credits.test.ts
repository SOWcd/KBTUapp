import { expect, it, vi } from 'vitest';
import type { CreditItem, Credits, PersonRef } from './api';
import { withoutMe } from './credits';

vi.mock('./api', () => ({ api: {}, ApiErr: class {} }));
vi.mock('./state/data.svelte', () => ({ data: {} }));
vi.mock('./state/lists', () => ({ creditsAnswer: vi.fn() }));
vi.mock('./state/session.svelte', () => ({ session: {} }));
vi.mock('./state/ui.svelte', () => ({ say: vi.fn() }));
vi.mock('./i18n/index.svelte', () => ({ t: (k: string) => k, i18n: { lang: 'en' } }));
vi.mock('./tg', () => ({ haptic: {} }));

const item = (en: string): CreditItem => ({ kind: 'code', text: { ru: en, kk: en, en }, on: '2026-11-01' });
const who = (id: number) => ({ id, name: `P${id}` }) as PersonRef;

it('my no takes me off every card at once, the Team and the idea included; my lines stay, each a nameless row', () => {
  const c: Credits = {
    founder: null,
    idea: { person: who(1), items: [item('idea')] },
    team: [{ person: who(1), items: [item('team')] }, { person: who(2), items: [item('other team')] }],
    people: [{ person: who(1), items: [item('a'), item('b')] }, { person: who(1), honor: true, items: [] }, { person: who(3), items: [item('c')] }],
    mine: null,
    version: 'cr3',
  };
  withoutMe(c, 1);
  expect(JSON.stringify(c)).not.toContain('"id":1');
  expect(c.team.map((p) => p.person.id)).toEqual([2]);
  expect(c.idea).toEqual({ person: null, items: [] });
  expect(c.people.map((p) => [p.person?.id ?? null, p.items.map((i) => i.text.en)])).toEqual([
    [null, ['a']], [null, ['b']], [3, ['c']], [null, ['team']], [null, ['idea']]]);
});
