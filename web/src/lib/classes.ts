// The timetable as a student lives it (Algorithms 12:00-13:00 and 13:00-14:00 in 388 "is one long class,
// you come to it once"): back-to-back classes of one subject in one room are one, from the first start to the last end;
// a break of up to 10 minutes still joins them. The List draws it as one row with "×2"/"×3" by its hours; the capsule, "I won't go" and
// the event sheet take it as one class.
import type { ClassItem } from './api';
import { at, dateInput, dayNo, OFFSET, parts, weekday } from './time';
import { finalsOn, noClasses, teaching, termOf, termsOf, type Terms } from './academic';
import { schoolOf } from './short';
import { areaOn, session } from './state/session.svelte';

/** a weekday's name in the app's language: 2024-01-01 was a Monday (noon UTC, the same day in Almaty) */
export const dayName = (wd: number): string => { const w = weekday(Date.UTC(2024, 0, wd, 12) / 1000); return w.charAt(0).toUpperCase() + w.slice(1); };

const mins = (hm: string): number => { const [h, m] = hm.split(':').map(Number); return h * 60 + m; };

export function joinClasses(list: ClassItem[]): ClassItem[] {
  const out: ClassItem[] = [];
  for (const c of [...list].sort((a, b) => a.weekday - b.weekday || mins(a.begins) - mins(b.begins))) {
    // not only the row before: another class may overlap the break
    const i = out.findIndex((p) => {
      const gap = mins(c.begins) - mins(p.ends);
      return p.weekday === c.weekday && p.subject === c.subject && p.room === c.room && gap >= 0 && gap <= 10;
    });
    if (i >= 0) out[i] = { ...out[i], ends: c.ends };
    else out.push(c);
  }
  return out;
}

export type Slot = { c: ClassItem; b: number; e: number };
const DAY = 86400;
/** My academic calendar by ID and school, as lib/academic's functions take it after the day: its terms, whether I am ISE's. */
export function myCalendar(): [Terms, boolean] {
  const s = session.me?.student;
  return [termsOf(s?.studentId), (s?.schoolSlug ?? schoolOf(s?.school)?.slug) === 'ise']; // the server's word: the orgs may not be in
}
/** The "Finals" row is for me now: a student with a portal account (not the store reviewer's made-up one), in the
 *  finals' days of my own calendar. `now`: the screen's clock. */
export const myFinals = (now: number): boolean => !!session.me?.student && !session.me.demo && areaOn('portal') && finalsOn(dateInput(now), ...myCalendar());
/** Whether my term has classes on `day` (YYYY-MM-DD). */
export const inTerm = (day: string): boolean => teaching(day, ...myCalendar());
const termed = (c: ClassItem): string => c.term ?? '2026-fall'; // a copy the phone kept from before weeks had a term is autumn's
/** The saved week while its term isn't over by my own calendar, or none: a copy kept on the phone, or a screen open across
 *  the switch, shows no past term's classes. A next term's, sent early, stays. */
export function weekNow(schedule: ClassItem[], now: number): ClassItem[] {
  const rank = (term: string) => term.replace('fall', 'winter'); // so a year's terms sort: spring, summer, autumn
  const term = rank(termOf(dateInput(now), ...myCalendar()));
  return schedule.filter((c) => rank(termed(c)) >= term);
}
/** The classes of local day `d` (dayNo) with their start and end as timestamps, in time order. */
export function classesOn(schedule: ClassItem[], d: number): Slot[] {
  const p = parts(d * DAY - OFFSET + 12 * 3600);
  const on = (hm: string) => { const [h, m] = hm.split(':').map(Number); return at(p.y, p.m, p.d, h, m); };
  const day = `${p.y}-${String(p.m + 1).padStart(2, '0')}-${String(p.d).padStart(2, '0')}`;
  if (!inTerm(day) || noClasses(day)) return [];
  const term = termOf(day, ...myCalendar());
  return schedule.filter((c) => c.weekday === (p.wd || 7) && termed(c) === term) // 1 = Monday … 7 = Sunday
    .map((c) => ({ c, b: on(c.begins), e: on(c.ends) })).sort((a, b) => a.b - b.b);
}
/** The days of the coming week (today and six more) with classes by my calendar. Empty past the last teaching week
 *  (week 15) and between terms: the Afisha then has no classes switch, never one on with nothing behind it.
 *  shortcut: no exams switch in its place; Uninet has each student's own exams (lib/uninet.ts `finals`), read them in as
 *  the timetable is when a switch is wanted. */
export const classDays = (schedule: ClassItem[], today: number): number[] =>
  Array.from({ length: 7 }, (_, i) => today + i).filter((d) => classesOn(schedule, d).length);
/** What's left of today: the class on now (if any) first, then the rest. */
export const classesLeft = (schedule: ClassItem[], now: number): Slot[] => classesOn(schedule, dayNo(now)).filter((x) => x.e > now);
/** A day's one timeline: classes and events by start time; at the same minute the class first (a club's event after
 *  the pair). `c` marks a class. */
export const byStart = (a: { at: number; c?: unknown }, b: { at: number; c?: unknown }) => a.at - b.at || +('c' in b) - +('c' in a);
