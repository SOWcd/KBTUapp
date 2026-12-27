// The picker's archive row: locked for others, open for the creator and for a look granted me (Me.looks, admin look-grant).
import { expect, it, vi } from 'vitest';

const me = vi.hoisted(() => ({ me: null as null | Record<string, unknown> }));
vi.mock('./session.svelte', () => ({ session: me }));
vi.mock('./data.svelte', () => ({ data: { orgs: [] } }));
vi.mock('./ui.svelte', () => ({ ui: { look: null, tryOn: null } }));
import { lookData } from './looks.svelte';

const locks = () => Object.fromEntries(lookData().rows.find(([label]) => label === 'look.gArchive')![1].map((k) => [k.id, 'locked' in k && k.locked]));

it('archived looks: locked for others, open for the creator and for those granted me', () => {
  me.me = { founder: false, memberships: [], looks: [] };
  expect(locks()).toEqual({ dota_ancient: true, dota_clash: true, dota_rune: true, sigil: true, autograph: true });
  me.me = { founder: true, memberships: [] };
  expect(locks()).toEqual({ dota_ancient: false, dota_clash: false, dota_rune: false, sigil: false, autograph: false });
  me.me = { founder: false, memberships: [], looks: ['dota_rune'] };
  expect(locks()).toEqual({ dota_ancient: true, dota_clash: true, dota_rune: false, sigil: true, autograph: true });
});
