import { beforeEach, expect, test, vi } from 'vitest';

const h = vi.hoisted(() => ({ session: { me: null as { student: { studentId: string; school: string } } | null } }));
vi.mock('./short', () => ({ schoolOf: (s?: string) => (s === 'ISE' ? { slug: 'ise' } : undefined) }));
vi.mock('./state/session.svelte', () => ({ session: h.session }));
vi.mock('./state/data.svelte', () => ({ data: {}, loadSchedule: vi.fn() }));
vi.mock('./api/client', () => ({ call: vi.fn() }));
import { FACTS } from './i18n/recap';
import { i18n } from './i18n/index.svelte';
import { classFacts, story } from './recap';

const c = (weekday: number, begins: string, ends: string, subject: string, room: string | null) => ({ weekday, begins, ends, subject, kind: null, room, teacher: null });
// Mondays a double in 388 (one class, 1 h 50 min), Wednesdays a class at eight
const week = [c(1, '09:00', '09:50', 'Algorithms', '388'), c(1, '10:00', '10:50', 'Algorithms', '388'), c(3, '08:00', '08:50', 'Physics', 'Online')];
const who = (studentId: string, school = 'SITE') => { h.session.me = { student: { studentId, school } }; };
beforeEach(() => { i18n.lang = 'en'; who('24B031234'); });

test("the semester's classes by the academic calendar, days off out, a double once", () => {
  expect(classFacts(week, '2026-12-25')).toEqual({
    classes: 28, hours: 36,                      // 13 Mondays (Oct 26 is a day off) and 15 Wednesdays
    day: { weekday: 1, classes: 1 }, room: { name: '388', hours: 24 }, early: { time: '08:00', mornings: 15 },
  });
  expect(classFacts([], '2026-12-25')).toBeNull();
  expect(classFacts(week, '2026-12-12')).toBeNull(); // still the last day of classes
});

test("a master's own term, and ISE's spring that begins early", () => {
  who('26MD0335');
  expect(classFacts(week, '2026-12-19')).toBeNull();
  expect(classFacts(week, '2026-12-25')).toMatchObject({ classes: 28, early: { mornings: 14 } }); // Sep 7 to Dec 19, Dec 16 off
  who('24B031234', 'ISE');
  expect(classFacts(week, '2027-01-03')).toMatchObject({ classes: 28 });
  const dated = (term: string) => week.map((x) => ({ ...x, term }));
  expect(classFacts(dated('2026-fall'), '2027-01-03')).toEqual(classFacts(week, '2027-01-03')); // the term changes nothing
  expect(classFacts(dated('2027-spring'), '2027-01-03')).toBeNull();
  expect(classFacts(week, '2027-01-04')).toBeNull(); // the week is next term's now
});

const campus = { students: 3104, friendships: 9000, events: 60, checkins: 800, memberships: 2100, posts: 400 };
const keys = (p: { key: string }[]) => p.map((x) => x.key);

test('a rich story is all mine, a thin one is filled from the campus, a guest reads the campus', () => {
  const rich = story({ mine: { no: 41, clubs: 2, events: 7, friends: 19, days: 22, chess: 5, chessWins: 3, posts: 4 }, campus }, classFacts(week, '2026-12-25'), 7);
  expect(keys(rich)).toEqual(['no', 'classes', 'room', 'early', 'clubs', 'events', 'friends', 'days', 'chessWins', 'posts']);
  expect(rich.every((p) => p.own)).toBe(true);
  const thin = story({ mine: { no: 3000, days: 1 }, campus }, null, 8); // one day is this very visit
  expect(keys(thin)).toEqual(['no', 'all.students', 'all.checkins', 'all.friendships', 'all.memberships']);
  expect(story({ mine: {}, campus }, null, 9).map((p) => p.own)).toEqual([false, false, false, false, false]);
  for (const p of [...rich, ...thin]) expect(p.line, p.key).not.toMatch(/[{}]|undefined|NaN/);
});

test('the heaviest day has the most classes, not the longest one; a day of one class, a lost match and two days in the app are no boast', () => {
  const two = classFacts([...week, c(2, '09:00', '09:50', 'History', '403'), c(2, '11:00', '11:50', 'English', '403')], '2026-12-25');
  expect(two!.day).toEqual({ weekday: 2, classes: 2 }); // Monday's one double is longer
  expect(story({ mine: {}, campus: {} }, two, 1).find((p) => p.key === 'day')!.value).toBe('Tuesday');
  expect(keys(story({ mine: { days: 2, chess: 15, chessWins: 1 }, campus: {} }, null, 1))).toEqual(['chess']);
});

test('no early start for who begins at noon, chess with no win says no zero', () => {
  const late = classFacts([c(2, '12:00', '12:50', 'Kazakh', '251')], '2026-12-25');
  expect(keys(story({ mine: { chess: 2 }, campus: {} }, late, 1))).toEqual(['classes', 'room', 'chess']);
});

test("friends' lines differ, one person's stay", () => {
  const line = (seed: number) => story({ mine: { friends: 5 }, campus: {} }, null, seed)[0].line;
  expect(line(10)).toBe(line(10));
  expect(line(10)).not.toBe(line(11));
});

test('every line has its variants in three languages with the same holes', () => {
  const holes = (x: unknown) => [...new Set(JSON.stringify(x).match(/\{\w+\}/g))].sort();
  for (const [key, f] of Object.entries(FACTS)) for (const lang of ['kk', 'en'] as const) {
    expect(f[lang].length, `${key} ${lang}`).toBe(f.ru.length);
    expect(f.ru.length).toBeGreaterThan(1);
    f.ru.forEach((ru, i) => expect(holes(f[lang][i]), `${key} ${lang} ${i}`).toEqual(holes(ru)));
  }
});
