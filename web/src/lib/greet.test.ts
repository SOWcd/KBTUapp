import { expect, test, vi } from 'vitest';
import { pickHi, nextUp, EVERY, type Next } from './greet';
import type { ClassItem, EventCard } from './api';
import { MASTER, TERMS } from './academic';
import { at, time } from './time';

const hhmm = () => '18:00';
const key = (now: number, next: Next | null = null, lastOpen: number | null = null, lastHi: number | null = null) =>
  pickHi(now, ', Aru', next, lastOpen, lastHi, hhmm)?.key ?? null;

test('useful facts first, then special days, absence, weekday, time of day', () => {
  const mon = at(2026, 11, 14, 9); // Monday 14 Dec 2026, 09:00, the exam weeks
  const cls: Next = { kind: 'class', title: 'Calculus · 301', at: mon + 1200, emoji: null };
  const ev: Next = { kind: 'event', title: 'Open mic', at: mon + 9 * 3600, emoji: null };
  expect(key(mon, cls, mon - 30 * 86400)).toBe('say.hi.class');
  expect(pickHi(mon, '', cls, null, null, hhmm)?.vars.n).toBe('20');
  expect(key(mon, ev)).toBe('say.hi.event');
  expect(key(mon, { ...cls, at: mon - 60 })).toBe('say.hi.exams'); // a class already running isn't news
  expect(key(at(2026, 11, 16, 12))).toBe('say.hi.independence');
  expect(key(at(2026, 2, 22, 12), null, at(2025, 0, 1))).toBe('say.hi.nauryz'); // a holiday beats the absence
  const tue = at(2026, 10, 10, 13); // Tuesday 10 Nov
  expect(key(tue, null, tue - 8 * 86400)).toBe('say.hi.back');
  expect(key(tue, null, tue - 2 * 86400)).toBe('say.hi.day');
  expect(key(at(2026, 10, 9, 8))).toBe('say.hi.monday');
  expect(key(at(2026, 10, 13, 19))).toBe('say.hi.friday');
  expect(key(at(2026, 10, 14, 15))).toBe('say.hi.weekend');
  expect([2, 6, 9, 14, 20, 23].map((h) => key(at(2026, 10, 10, h))))
    .toEqual(['say.hi.late', 'say.hi.early', 'say.hi.morning', 'say.hi.day', 'say.hi.evening', 'say.hi.night']);
  expect(key(at(2027, 0, 1, 3))).toBe('say.hi.late'); // a holiday doesn't greet at 3 a.m.
});

test('what is next: a future class within the hour, else my event later today, never a running class', () => {
  const now = at(2026, 10, 10, 13);
  const c = (b: number) => ({ c: { subject: 'Calculus' } as ClassItem, b, e: b + 3000 });
  const ev = (startsAt: number, status = 'going') =>
    ({ title: 'Open mic', startsAt, status: 'published', my: { status }, emoji: 'microphone_3d', org: { emoji: null } }) as unknown as EventCard;
  const up = (slots: ReturnType<typeof c>[], events: EventCard[]) => nextUp(now, slots, events, (x) => x.subject, () => 'books_3d');
  expect(up([c(now - 600), c(now + 1800)], [])).toMatchObject({ kind: 'class', at: now + 1800 }); // the running one skipped
  expect(up([c(now - 600)], [ev(now + 5 * 3600)])).toMatchObject({ kind: 'event', title: 'Open mic', at: now + 5 * 3600 });
  expect(up([c(now + 2 * 3600)], [ev(now - 600), ev(now + 3600, 'hold'), ev(now + 12 * 3600)])).toBeNull(); // started, not mine, tomorrow
});

test('every launch is recorded; the absence counts from the launch before', async () => {
  const store = new Map<string, string>([['kb-open', String(at(2026, 10, 1, 12))]]);
  vi.stubGlobal('localStorage', { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v) });
  const launch = async () => { vi.resetModules(); return import('./greet'); };
  const now = at(2026, 10, 10, 13);
  (await launch()).opened(now - 3600); // a deep-link launch after 9 days: no greeting, still recorded
  expect(store.get('kb-open')).toBe(String(now - 3600));
  const g = await launch();
  g.opened(now);
  expect(g.hiNow(now + 5, '', null, hhmm)?.key).toBe('say.hi.day'); // not "long time no see"
  store.set('kb-open', String(now - 8 * 86400)); store.delete('kb-hi');
  const h = await launch();
  h.opened(now); // at mount; the greeting later in the same launch still sees the launch before
  expect(h.hiNow(now + 5, '', null, hhmm)?.key).toBe('say.hi.back');
  vi.unstubAllGlobals();
});

test('at most once per three hours', () => {
  const now = at(2026, 10, 10, 13);
  expect(key(now, null, null, now - EVERY + 60)).toBeNull();
  expect(key(now, null, null, now - EVERY)).toBe('say.hi.day');
  expect(key(now, null, null, now + 3600)).toBe('say.hi.day'); // a clock moved back doesn't silence it
});

test('a once-greeting is said one time per phone', async () => {
  const store = new Map<string, string>();
  vi.stubGlobal('localStorage', { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v) });
  const { once } = await import('./greet');
  expect([once('kb-hi-o21'), once('kb-hi-o21'), once('kb-hi-o5')]).toEqual([true, false, true]);
  vi.unstubAllGlobals();
});

test('more moments: holidays, KBTU dates from the calendar, the season', () => {
  const k12 = (y: number, m: number, d: number) => key(at(y, m, d, 12));
  expect([k12(2027, 4, 1), k12(2027, 4, 7), k12(2027, 4, 9), k12(2027, 6, 6), k12(2026, 7, 30), k12(2026, 9, 25), k12(2026, 10, 17), k12(2026, 9, 5)])
    .toEqual(['say.hi.unity', 'say.hi.defender', 'say.hi.victory', 'say.hi.capital', 'say.hi.constitution', 'say.hi.republic', 'say.hi.students', __BRAND__ ? 'say.hi.teachers' : 'say.hi.birthday']);
  expect(k12(2026, 9, 4)).toBe('say.hi.weekend');
  expect(k12(2026, 9, 11)).toBe('say.hi.weekend');
  expect(k12(2027, 0, 18)).toBe('say.hi.termStart'); // spring's first day, beats Monday
  expect(k12(2026, 8, 1)).toBe('say.hi.sep1');
  expect(k12(2026, 11, 6)).toBe('say.hi.weekend'); // a week and a day before the exams
  expect(k12(2026, 11, 8)).toBe('say.hi.exams');
  expect(k12(2026, 11, 26)).toBe('say.hi.newYearWeek');
  expect(k12(2026, 11, 31)).toBe('say.hi.newYear');
  expect(k12(2027, 0, 3)).toBe('say.hi.sessionDone'); // after New Year's own days
  expect(k12(2027, 4, 29)).toBe('say.hi.sessionDone');
  expect(k12(2027, 5, 7)).toBe('say.hi.day'); // summer term's start isn't everyone's
  expect(pickHi(at(2026, 11, 8, 12), '', null, null, null, hhmm, [], [])?.key).toBe('say.hi.day'); // no calendar (a client's app)
});

test("Teachers' Day is October 5, never the first Sunday on another date", () => {
  for (const [year, sunday] of [[2026, 4], [2027, 3], [2028, 1]]) {
    expect(key(at(year, 9, sunday, 12))).toBe('say.hi.weekend');
    // The app's birthday has priority on the same date; a client's app has no KBTU birthday.
    expect(key(at(year, 9, 5, 12))).toBe(__BRAND__ ? 'say.hi.teachers' : 'say.hi.birthday');
  }
});

test('academic greetings cross New Year using the selected calendar and stop after five days', () => {
  const hi = (y: number, m: number, d: number, terms = TERMS) => pickHi(at(y, m, d, 12), '', null, null, null, time, [], terms)?.key;
  expect(hi(2027, 0, 3)).toBe('say.hi.sessionDone');
  expect(hi(2027, 0, 3, MASTER)).toBe('say.hi.exams');
  expect(hi(2027, 0, 4)).toBe('say.hi.sessionDone');
  expect(hi(2027, 0, 5)).toBe('say.hi.day');
  expect(hi(2027, 0, 8, MASTER)).toBe('say.hi.exams');
  expect(hi(2027, 0, 9, MASTER)).toBe('say.hi.sessionDone');
  expect(hi(2027, 0, 13, MASTER)).toBe('say.hi.sessionDone');
  expect(hi(2027, 0, 14, MASTER)).toBe('say.hi.day');
  expect(hi(2028, 0, 18)).toBe('say.hi.day'); // last year's calendar must not repeat
});

test('the timetable: a free window, the day done; a holiday beats them, they beat the exam season', () => {
  const day = (y: number, m: number, d: number, h: number) => at(y, m, d, h);
  const slot = (b: number, e: number) => ({ c: { subject: 'Calculus' } as ClassItem, b, e });
  const tue = (h: number) => day(2026, 10, 10, h);
  const tt = [slot(tue(9), tue(11)), slot(tue(15), tue(16))];
  const hi = (now: number, today: ReturnType<typeof slot>[]) => pickHi(now, ', Aru', null, null, null, hhmm, today);
  expect(hi(tue(13), tt)).toMatchObject({ key: 'say.hi.gap', vars: { name: ', Aru', time: '18:00' } });
  expect(hi(tue(10), tt)?.key).toBe('say.hi.morning'); // in class
  expect(hi(tue(17), tt)?.key).toBe('say.hi.done');
  expect(hi(tue(20), tt)?.key).toBe('say.hi.evening'); // long done
  expect(hi(tue(7), tt)?.key).toBe('say.hi.early');
  expect(hi(tue(13), [])?.key).toBe('say.hi.day'); // no timetable is not a free window
  expect(hi(tue(17), [])?.key).toBe('say.hi.day'); // nor a finished school day
  const dec = (h: number) => day(2026, 11, 8, h);
  expect(hi(dec(13), [slot(dec(9), dec(12))])?.key).toBe('say.hi.done');
  const n17 = (h: number) => day(2026, 10, 17, h);
  expect(hi(n17(13), [slot(n17(9), n17(12))])?.key).toBe('say.hi.students');
});

test('the day-done window starts at the latest end, including overlapping classes', () => {
  const tue = (h: number) => at(2026, 10, 10, h);
  const today = [[9, 15], [10, 11]].map(([b, e]) => ({ c: { subject: 'Calculus' } as ClassItem, b: tue(b), e: tue(e) }));
  const hi = (h: number) => pickHi(tue(h), '', null, null, null, time, today)?.key;
  expect(hi(14)).toBe('say.hi.day'); // the earlier-starting class still runs
  expect(hi(15)).toBe('say.hi.done');
  expect(hi(17)).toBe('say.hi.done');
  expect(hi(19)).toBe('say.hi.evening');
});

test("a friend's event today, after my own", () => {
  const now = at(2026, 10, 10, 13);
  const ev = (startsAt: number, my: unknown, friends: string[]) =>
    ({ title: 'Open mic', startsAt, status: 'published', my, friends: friends.map((name) => ({ name })), emoji: null, org: { emoji: null } }) as unknown as EventCard;
  const up = (events: EventCard[]) => nextUp(now, [], events, () => '', () => '');
  const f = up([ev(now + 3600, null, []), ev(now + 7200, null, ['Dana Sadykova', 'Timur'])]);
  expect(f).toMatchObject({ kind: 'friend', who: 'Dana', at: now + 7200 });
  expect(up([ev(now + 7200, { status: 'going' }, []), ev(now + 3600, null, ['Dana'])])).toMatchObject({ kind: 'event' });
  expect(up([ev(now + 86400, null, ['Dana']), ev(now - 60, null, ['Dana'])])).toBeNull(); // tomorrow, started
  expect(pickHi(now, '', f, null, null, hhmm)).toMatchObject({ key: 'say.hi.friend', vars: { who: 'Dana', what: 'Open mic', time: '18:00' } });
});

test("a friend's event uses Almaty's day across the UTC date and year boundaries", () => {
  const ev = (startsAt: number) => ({ title: 'Open mic', startsAt, status: 'published', my: null,
    friends: [{ name: 'Dana' }], emoji: null, org: { emoji: null } }) as unknown as EventCard;
  const up = (now: number, event: EventCard) => nextUp(now, [], [event], () => '', () => '');
  const utc = (s: string) => Date.parse(s) / 1000;
  expect(up(utc('2026-12-31T18:00:00Z'), ev(utc('2026-12-31T19:00:00Z')))).toBeNull(); // 23:00 -> tomorrow 00:00
  const now = utc('2026-12-31T19:01:00Z'), next = up(now, ev(utc('2027-01-01T01:00:00Z')));
  expect(pickHi(now, '', next, null, null, time)).toMatchObject({ key: 'say.hi.friend', vars: { time: '06:00' } });
  expect(pickHi(now + EVERY - 1, '', next, null, now, time)).toBeNull();
});
