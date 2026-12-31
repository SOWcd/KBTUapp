import { beforeEach, expect, it, vi } from 'vitest';
import type { EventFull } from '../../lib/api';

const h = vi.hoisted(() => ({ event: vi.fn(), importResearch: vi.fn(), kept: null as unknown, ApiErr: class extends Error { constructor(public code: string, message?: string) { super(message || code); } } }));
vi.mock('../../lib/api', () => ({ api: { event: h.event, importResearch: h.importResearch }, ApiErr: h.ApiErr, original: (e: unknown) => e, staffEvents: new Set(), staffOrg: { id: null, full: false } }));
vi.mock('../../lib/state/ui.svelte', () => ({ close: vi.fn(), say: vi.fn() }));
vi.mock('../../lib/state/data.svelte', () => ({ data: { orgs: [] }, phrase: (k: string) => k }));
vi.mock('../../lib/state/session.svelte', () => ({ session: { board: '1', me: { name: 'Ann', student: {}, memberships: [{ org: { id: 1, name: 'SITE', kind: 'school' }, role: 'president' }] } } }));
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

// a Google form's link in a new event's text (lib/formTakeover): its questions become the sign-up's own
const sheet = { title: 'Debates', goal: '', skipped: [], questions: [{ type: 'long', label: 'Name', required: true }, { type: 'long', label: 'Phone', required: true },
  { type: 'choice', label: 'Course', required: true, options: ['1', '2'], other: false }] };
async function typed(description: string) {
  const ed = new Editor({ overlay: { id: 1 } as never, org: 1, staff: false });
  ed.f.description = description;
  ed.formScan();
  await vi.advanceTimersByTimeAsync(1000);
  return ed;
}

it('a new event takes the form over: its questions, the phone switch, the link out of the text; Undo puts it all back', async () => {
  vi.useFakeTimers();
  h.importResearch.mockResolvedValueOnce(sheet);
  const ed = await typed('Debates tonight. Sign up: https://forms.gle/AbC123\nSee you!');
  expect(h.importResearch).toHaveBeenCalledWith('https://forms.gle/AbC123');
  expect(ed.f.form).toEqual([{ label: 'Course', kind: 'choice', opts: '1, 2', required: true }]); // the name dropped, the phone a switch
  expect([ed.f.needsPhone, ed.f.description, ed.dirty]).toEqual([true, 'Debates tonight. Sign up:\nSee you!', true]);
  expect(ed.input().form).toEqual([{ label: 'Course', kind: 'choice', options: ['1', '2'], required: true }]);
  ed.formFrom!.undo!();
  expect([ed.f.form, ed.f.needsPhone, ed.formFrom]).toEqual([[], false, null]);
  expect(ed.f.description).toContain('https://forms.gle/AbC123');
  ed.formScan(); await vi.advanceTimersByTimeAsync(1000);
  expect(h.importResearch).toHaveBeenCalledTimes(1); // taken back: not read again
  vi.useRealTimers(); h.importResearch.mockReset();
});

it.each([['signin', 'ed.formSignin'], ['form', 'ed.formUnread']])('a form that cannot be read (%s) keeps its link, with the reason', async (why, line) => {
  vi.useFakeTimers();
  h.importResearch.mockRejectedValueOnce(new h.ApiErr('not_found', why));
  const ed = await typed('Sign up: https://forms.gle/AbC123');
  expect([ed.f.description, ed.f.form, ed.formWhy]).toEqual(['Sign up: https://forms.gle/AbC123', [], line]);
  vi.useRealTimers(); h.importResearch.mockReset();
});

it('an event already made keeps its form link: nothing is read', async () => {
  const ed = await open({ description: 'Sign up: https://forms.gle/AbC123' });
  vi.useFakeTimers();
  ed.formScan(); await vi.advanceTimersByTimeAsync(1000);
  expect([h.importResearch.mock.calls.length, ed.f.description]).toEqual([0, 'Sign up: https://forms.gle/AbC123']);
  vi.useRealTimers();
});
