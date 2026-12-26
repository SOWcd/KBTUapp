import { expect, test, vi } from 'vitest';

// who is looking comes from the app's state, which needs a page: a guest here (the bachelor's calendar)
vi.mock('./short', () => ({ schoolOf: () => undefined }));
const session = vi.hoisted(() => ({ me: null as null | { student: { studentId: string; school: string; schoolSlug: string } } }));
vi.mock('./state/session.svelte', () => ({ session }));
import { byStart, classDays, classesLeft, classesOn, joinClasses, weekNow } from './classes';
import { at, dayNo } from './time';

const c = (weekday: number, begins: string, ends: string, subject = 'Algorithms', room: string | null = '388') =>
  ({ weekday, begins, ends, subject, kind: null, room, teacher: null });

test('back-to-back classes of one subject in one room are one class', () => {
  expect(joinClasses([c(3, '13:00', '14:00'), c(3, '12:00', '13:00'), c(3, '14:00', '15:00', 'Kazakh', '251')]))
    .toEqual([c(3, '12:00', '14:00'), c(3, '14:00', '15:00', 'Kazakh', '251')]);                     // the owner's Wednesday
  expect(joinClasses([c(1, '12:00', '12:50'), c(1, '13:00', '13:50'), c(1, '14:00', '14:50')])).toEqual([c(1, '12:00', '14:50')]);
  expect(joinClasses([c(1, '12:00', '13:00'), c(1, '13:00', '14:00', 'Algorithms', '376')])).toHaveLength(2); // another room
  expect(joinClasses([c(1, '12:00', '13:00'), c(1, '13:30', '14:30')])).toHaveLength(2);                      // a long break
  expect(joinClasses([c(1, '12:00', '13:00'), c(2, '13:00', '14:00')])).toHaveLength(2);                      // another day
  // another class over the break between the two
  expect(joinClasses([c(1, '09:00', '09:50'), c(1, '09:15', '09:45', 'Physics'), c(1, '10:00', '10:50')]))
    .toEqual([c(1, '09:00', '10:50'), c(1, '09:15', '09:45', 'Physics')]);
});

test("ISE's own term by the server's word, before the list of schools is in", () => {
  const mon = [{ ...c(1, '10:00', '11:00'), term: '2027-spring' }], day = dayNo(at(2027, 0, 11, 9, 0)); // Mon, Jan 11 2027: ISE's classes run, the others' don't
  expect(classesOn(mon, day)).toEqual([]);
  session.me = { student: { studentId: '24B000000', school: 'International School of Economics', schoolSlug: 'ise' } };
  try { expect(classesOn(mon, day)).toHaveLength(1); } finally { session.me = null; }
});

test("a day's classes with their times, and what's left of today", () => {
  const wed = at(2026, 9, 21, 12, 30);                                   // Wed, Oct 21 2026, 12:30 in Almaty
  const week = [c(3, '14:00', '15:00', 'Kazakh', '251'), c(3, '12:00', '13:00'), c(3, '09:00', '10:00', 'Physics'), c(4, '09:00', '10:00')];
  expect(classesOn(week, dayNo(wed)).map((x) => x.c.subject)).toEqual(['Physics', 'Algorithms', 'Kazakh']);
  expect(classesOn(week, dayNo(wed))[1].b).toBe(at(2026, 9, 21, 12, 0));
  expect(classesLeft(week, wed).map((x) => x.c.subject)).toEqual(['Algorithms', 'Kazakh']); // the one on now first
});

test('no classes on a day off of the academic calendar', () => {
  const mon = [c(1, '10:00', '11:40', 'PE')];
  expect(classesOn(mon, dayNo(at(2026, 9, 26, 9, 0)))).toEqual([]);     // Mon, Oct 26 2026: classes online, asynchronous
  expect(classesLeft(mon, at(2026, 9, 26, 10, 30))).toEqual([]);
  expect(classesOn(mon, dayNo(at(2026, 10, 2, 9, 0)))).toHaveLength(1); // Mon, Nov 2: a normal day
});

test("a day's timeline: by start time, a class first at the same minute", () => {
  const items = [{ at: 17, k: 'e2' }, { at: 15, k: 'e1' }, { at: 16, k: 'c2', c: 1 }, { at: 14, k: 'c1', c: 1 }, { at: 15, k: 'c15', c: 1 }, { at: 3, k: 'running' }];
  expect(items.sort(byStart).map((x) => x.k)).toEqual(['running', 'c1', 'c15', 'e1', 'c2', 'e2']);
});

test('no classes after the last teaching day: none in week 16', () => {
  const week = [1, 2, 3, 4, 5, 6, 7].map((wd) => c(wd, '10:00', '11:00'));
  expect(classesOn(week, dayNo(at(2026, 11, 12, 9, 0)))).toHaveLength(1); // Sat, Dec 12: the last day of week 15
  for (const d of [14, 15, 25]) expect(classesOn(week, dayNo(at(2026, 11, d, 9, 0)))).toEqual([]);
  expect(classesOn(week.map((x) => ({ ...x, term: '2027-spring' })), dayNo(at(2027, 0, 19, 9, 0)))).toHaveLength(1);  // spring's rows start it again
});

test('the Afisha\'s classes switch: on through week 15, gone in the exams and with no timetable', () => {
  const fri = [c(5, '09:00', '10:00')];
  expect(classDays(fri, dayNo(at(2026, 11, 7, 9, 0)))).toEqual([dayNo(at(2026, 11, 11))]); // Mon, Dec 7: week 15, Friday's class
  expect(classDays(fri, dayNo(at(2026, 11, 12, 9, 0)))).toEqual([]);                      // Sat, Dec 12: the last day of classes
  expect(classDays(fri, dayNo(at(2026, 11, 17, 9, 0)))).toEqual([]);                      // Thu, Dec 17: the exams
  expect(classDays([], dayNo(at(2026, 10, 2, 9, 0)))).toEqual([]);                        // mid-term, nothing in the timetable
});

test("autumn's week is on no spring day, ISE's six days ahead neither; a copy with no term is autumn's", () => {
  const mon = [{ ...c(1, '10:00', '11:00'), term: '2026-fall' }], spring = [{ ...mon[0], term: '2027-spring' }];
  expect(classesOn(mon, dayNo(at(2026, 11, 7, 9, 0)))).toHaveLength(1);
  expect(classesOn(spring, dayNo(at(2026, 11, 7, 9, 0)))).toEqual([]);
  for (const d of [7, 8, 12, 18]) expect(classDays(mon, dayNo(at(2027, 0, d, 9, 0)))).toEqual([]);
  expect(classDays(spring, dayNo(at(2027, 0, 12, 9, 0)))).toEqual([dayNo(at(2027, 0, 18))]);
  expect(classDays([c(1, '10:00', '11:00')], dayNo(at(2027, 0, 12, 9, 0)))).toEqual([]);
  // the week kept on the phone: there until my own switch day, a next term's sent early all along
  for (const old of [mon, [c(1, '10:00', '11:00')]]) {
    expect(weekNow(old, at(2027, 0, 7, 23, 59))).toEqual(old);
    expect(weekNow(old, at(2027, 0, 8, 0, 0))).toEqual([]);
  }
  for (const [m, d] of [[11, 29], [0, 8]]) expect(weekNow(spring, at(m ? 2026 : 2027, m, d, 9, 0))).toEqual(spring);
  session.me = { student: { studentId: '24B000000', school: 'International School of Economics', schoolSlug: 'ise' } };
  try {
    for (const [m, d] of [[11, 29], [0, 3], [0, 4]]) expect(classDays(mon, dayNo(at(m ? 2026 : 2027, m, d, 9, 0)))).toEqual([]);
    expect(classDays(spring, dayNo(at(2026, 11, 29, 9, 0)))).toEqual([dayNo(at(2027, 0, 4))]);
  } finally { session.me = null; }
  session.me = { student: { studentId: '26MD0335', school: 'SITE', schoolSlug: 'site' } };
  try { for (const d of [11, 12, 18]) expect(classDays(mon, dayNo(at(2027, 0, d, 9, 0)))).toEqual([]); } finally { session.me = null; }
});
