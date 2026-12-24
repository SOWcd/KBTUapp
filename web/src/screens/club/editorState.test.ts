import { beforeEach, expect, it, vi } from 'vitest';
import type { EventFull } from '../../lib/api';

const h = vi.hoisted(() => ({ event: vi.fn(), kept: null as unknown }));
vi.mock('../../lib/api', () => ({ api: { event: h.event }, original: (e: unknown) => e, staffEvents: new Set(), staffOrg: { id: null, full: false } }));
vi.mock('../../lib/state/ui.svelte', () => ({ close: vi.fn(), say: vi.fn() }));
vi.mock('../../lib/state/data.svelte', () => ({ data: { orgs: [] }, phrase: (k: string) => k }));
vi.mock('../../lib/state/session.svelte', () => ({ session: { me: { name: 'Ann', student: {}, memberships: [{ org: { id: 1, name: 'SITE', kind: 'school' }, role: 'president' }] } } }));
vi.mock('../../lib/draft', () => ({ useDraft: () => ({ read: () => h.kept, track: vi.fn(), discard: vi.fn() }) }));
vi.mock('../../lib/i18n/index.svelte', () => ({ t: (k: string) => k, placeOf: (p: string) => p, i18n: { lang: 'en' } }));
vi.mock('../../lib/i18n/staff', () => ({ sw: (k: string) => k, swn: (k: string) => k }));
vi.mock('../../lib/tg', () => ({ haptic: { ok: vi.fn(), tap: vi.fn() } }));
vi.mock('./editorKri.svelte', () => ({ Kri: class {} }));
vi.mock('./eventMedia.svelte', () => ({ BRAND: '#000000', COLORS: ['#000000'], FORMATS: [], FMT_NAME: {}, createEventMedia: () => ({ uploads: false, vids: {} }) }));
import { Editor } from './editorState.svelte';

const event = (patch: Partial<EventFull> = {}) => ({ id: 5, status: 'published', title: 'Quiz', description: '', startsAt: 2e9, endsAt: null, place: '', placeUrl: null,
  online: false, cover: null, slides: [], seats: null, visibility: 'public', ...patch }) as EventFull;
async function open(patch?: Partial<EventFull>) {
  h.event.mockResolvedValueOnce(event(patch));
  const ed = new Editor({ overlay: { id: 1 } as never, org: 1, id: 5, staff: false });
  ed.load();
  await vi.waitFor(() => expect(ed.loading).toBe(false));
  return ed;
}
beforeEach(() => { h.kept = null; });

it('the school switch alone is a change to save and to lose; put back or left, it is none', async () => {
  const ed = await open();
  expect(ed.dirty).toBe(false);
  ed.schoolOnly = true;
  expect(ed.dirty).toBe(true);
  ed.schoolOnly = false;
  expect(ed.dirty).toBe(false);
  ed.schoolOnly = true;
  ed.closeClean();
  expect(ed.dirty).toBe(false);
});

it.each([{}, { online: true }])('a kept place comes back as the place, not behind "to be confirmed" or "online" (%o)', async (was) => {
  h.kept = { fields: { place: { before: '', value: 'Atrium' } }, announcement: '' };
  const ed = await open(was);
  expect([ed.f.place, ed.f.tba, ed.f.online]).toEqual(['Atrium', false, false]);
  expect(ed.input()).toMatchObject({ place: 'Atrium', online: false });
});
