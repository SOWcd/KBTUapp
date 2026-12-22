import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { ClassItem, EventCard, Me, Org } from '../api';

const h = vi.hoisted(() => ({
  session: { me: null as Me | null },
  data: { schedule: [] as ClassItem[], events: [] as EventCard[], orgs: [] as Org[] },
  skipped: new Set<string>(), store: new Map<string, string>(), say: vi.fn(),
}));
vi.mock('../api', () => ({ api: {} }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k, subjectOf: (c: ClassItem) => c.subject }));
vi.mock('../i18n/subjects', () => ({ classEmoji: () => 'books_3d' }));
vi.mock('../tg', () => ({ inTelegram: false, onComputer: false, tg: {} }));
vi.mock('./data.svelte', () => ({ data: h.data, phrase: (k: string) => k }));
vi.mock('./skips', () => ({ skipped: h.skipped, classKey: () => '' }));
vi.mock('./openers', () => ({ lazy: vi.fn() }));
vi.mock('./session.svelte', () => ({ session: h.session }));
vi.mock('./ui.svelte', () => ({ say: h.say, open: vi.fn(), moment: vi.fn() }));

import { at } from '../time';
import { EVERY } from '../greet';
import { greet } from './moments';

beforeEach(() => {
  h.session.me = null;
  h.data.schedule = []; h.data.events = [];
  h.data.orgs = [{ kind: 'school', slug: 'ise', name: 'International School of Economics', abbr: 'ISE' } as Org];
  h.skipped.clear(); h.store.clear(); h.say.mockClear();
  vi.stubGlobal('localStorage', { getItem: (k: string) => h.store.get(k) ?? null, setItem: (k: string, v: string) => h.store.set(k, v) });
  vi.useFakeTimers();
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it.each([null, { student: null, memberships: [] } as unknown as Me])('guests get no academic greetings (%j)', (me) => {
  h.session.me = me;
  for (const [year, month, day, expected] of [
    [2026, 11, 8, 'say.hi.day'], [2027, 0, 3, 'say.hi.weekend'], [2027, 0, 18, 'say.hi.day'],
  ] as const) {
    h.store.clear(); h.say.mockClear();
    vi.setSystemTime(at(year, month, day, 12) * 1000);
    greet();
    expect(h.say).toHaveBeenCalledWith(expected, expect.any(String));
  }
});

it('students use their own calendar even without an imported timetable', () => {
  vi.setSystemTime(at(2027, 0, 3, 12) * 1000);
  for (const [studentId, expected] of [['26B0000', 'say.hi.sessionDone'], ['26M0000', 'say.hi.exams']]) {
    h.session.me = { student: { firstName: 'Test', studentId }, memberships: [] } as unknown as Me;
    h.store.clear(); h.say.mockClear();
    greet();
    expect(h.say).toHaveBeenCalledWith(__BRAND__ ? 'say.hi.weekend' : expected, expect.any(String));
  }
});

it.each(['ISE', 'International School of Economics'])('ISE students use their school dates (%s)', (school) => {
  h.session.me = { student: { firstName: 'Test', studentId: '26B0000', school }, memberships: [] } as unknown as Me;
  for (const [month, day, expected, branded] of [
    [0, 3, 'say.hi.weekend', 'say.hi.weekend'],
    [0, 4, 'say.hi.termStart', 'say.hi.day'],
    [0, 18, 'say.hi.day', 'say.hi.day'],
    [3, 19, 'say.hi.exams', 'say.hi.day'],
    [3, 25, 'say.hi.sessionDone', 'say.hi.weekend'],
    [4, 11, 'say.hi.day', 'say.hi.day'],
  ] as const) {
    h.store.clear(); h.say.mockClear();
    vi.setSystemTime(at(2027, month, day, 12) * 1000);
    greet();
    expect(h.say).toHaveBeenCalledWith(__BRAND__ ? branded : expected, expect.any(String));
  }
});

it('repeated launch calls cannot greet again within three hours', () => {
  const now = at(2027, 0, 3, 12);
  vi.setSystemTime(now * 1000);
  greet(); greet();
  vi.setSystemTime((now + EVERY - 1) * 1000);
  greet();
  expect(h.say).toHaveBeenCalledTimes(1);
  vi.setSystemTime((now + EVERY) * 1000);
  greet();
  expect(h.say).toHaveBeenCalledTimes(2);
});
