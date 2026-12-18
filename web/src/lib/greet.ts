// The launch toast that greets a student by name (App.svelte greet()). What it says, most useful first: my class
// within the hour > my event today > a friend's event today > a holiday or a KBTU date > a free window or the day's
// classes done > the season (New Year week, exams) > back after a long absence > the day of the week > the time of day. At most once per 3 hours, so it stays a small surprise. Each key is a `|` list (phrase()).
import type { Key } from './i18n/index.svelte';
import type { ClassItem, EventCard } from './api';
import type { Slot } from './classes';
import { dayNo, dateInput, parts } from './time';
import { span, TERMS, type Terms } from './academic';

export const EVERY = 3 * 3600; // at most one greeting per this many seconds
const AWAY = 7 * 86400;        // "welcome back" after a week without opening the app

/** What's next for me: a class or an event of mine. */
export interface Next { kind: string; title: string; at: number; emoji: string | null; who?: string }

/** My next class within the hour, else my event later today, else an event later today a friend goes to: only what's
 *  still ahead (a running class isn't news, the capsule's choice would hide a later one). `slots`: today's classes left,
 *  without the ones I'll skip. */
export function nextUp(now: number, slots: Slot[], events: EventCard[], title: (c: ClassItem) => string, emoji: (c: ClassItem) => string): Next | null {
  const c = slots.find((x) => x.b > now && x.b - now <= 3600);
  if (c) return { kind: 'class', title: title(c.c), at: c.b, emoji: emoji(c.c) };
  const later = events.filter((e) => e.status !== 'cancelled' && e.startsAt > now && dayNo(e.startsAt) === dayNo(now));
  const e = later.find((e) => e.my?.status === 'going');
  if (e) return { kind: 'event', title: e.title, at: e.startsAt, emoji: e.emoji ?? e.org.emoji ?? null };
  const f = later.find((e) => !e.my && e.friends?.length); // the server's list is already privacy-filtered
  return f ? { kind: 'friend', title: f.title, at: f.startsAt, emoji: f.emoji ?? f.org.emoji ?? null, who: f.friends[0].name.split(' ')[0] } : null;
}
export interface Hi { key: Key; vars: Record<string, string>; emoji: string }

// Fixed dates: Kazakhstan's public holidays (Labour Code art. 84, as academic.ts HOLIDAYS), Students' and Teachers'
// Days, the app's birthday. Christmas and the lunar Kurban Ait are left out.
const DAYS: [m: number, from: number, to: number, key: Key, emoji: string][] = [
  [11, 31, 31, 'say.hi.newYear', 'party_popper_3d'], [0, 1, 2, 'say.hi.newYear', 'party_popper_3d'],
  [2, 8, 8, 'say.hi.march8', 'blue_heart_3d'],
  [2, 21, 23, 'say.hi.nauryz', 'sparkles_3d'],
  [4, 1, 1, 'say.hi.unity', 'blue_heart_3d'], [4, 7, 7, 'say.hi.defender', 'sparkles_3d'], [4, 9, 9, 'say.hi.victory', 'sparkles_3d'],
  [6, 6, 6, 'say.hi.capital', 'sparkles_3d'], [7, 30, 30, 'say.hi.constitution', 'sparkles_3d'],
  [8, 1, 1, 'say.hi.sep1', 'books_3d'],
  [9, 5, 5, 'say.hi.birthday', 'party_popper_3d'], [9, 5, 5, 'say.hi.teachers', 'blue_heart_3d'],
  [9, 25, 25, 'say.hi.republic', 'sparkles_3d'],
  [10, 17, 17, 'say.hi.students', 'partying_face_3d'],
  [11, 16, 16, 'say.hi.independence', 'sparkles_3d'],
];
const DAY = 86400;
const shift = (d: string, n: number) => dateInput(Date.parse(d) / 1000 + n * DAY); // YYYY-MM-DD n days on (UTC midnight + OFFSET stays that day)

/** A KBTU date from my calendar: a school's own row overrides the general dates, as in the academic calendar. */
function termDay(today: string, terms: Terms, school?: string): [Key, string] | null {
  for (const x of terms) {
    if (x.key === 'summer') continue; // an optional term: its start isn't everyone's
    const row = (k: string) => x.rows.find((r) => r.key === k && r.who === school) ?? x.rows.find((r) => r.key === k && !r.who);
    const study = row('study'), exams = row('exams');
    if (study && span(study)[0] === today) return ['say.hi.termStart', 'books_3d'];
    if (!exams) continue;
    const [a, b] = span(exams);
    if (today > b && today <= shift(b, 5)) return ['say.hi.sessionDone', 'party_popper_3d'];
    if (today >= shift(a, -7) && today <= b) return ['say.hi.exams', 'books_3d'];
  }
  return null;
}
const cut = (s: string, n = 22) => (s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s);

/** The greeting for this launch, or null: greeted less than EVERY ago. `time` formats a timestamp as 18:00.
 *  `today`: all of today's classes I go to; `terms`: my academic calendar; `school`: my school's slug. */
export function pickHi(now: number, name: string, next: Next | null, lastOpen: number | null, lastHi: number | null,
  time: (ts: number) => string, today: Slot[] = [], terms: Terms = TERMS, school?: string): Hi | null {
  if (lastHi && now - lastHi < EVERY && now >= lastHi) return null;
  const p = parts(now), h = p.h, vars = { name };
  if (next?.kind === 'class' && next.at > now) {
    return { key: 'say.hi.class', vars: { what: cut(next.title, 26), n: String(Math.ceil((next.at - now) / 60)) }, emoji: next.emoji ?? 'books_3d' };
  }
  if (next?.kind === 'event' && next.at > now) {
    return { key: 'say.hi.event', vars: { what: cut(next.title), time: time(next.at) }, emoji: next.emoji ?? 'party_popper_3d' };
  }
  if (next?.kind === 'friend' && next.at > now) {
    return { key: 'say.hi.friend', vars: { who: cut(next.who ?? '', 14), what: cut(next.title), time: time(next.at) }, emoji: next.emoji ?? 'party_popper_3d' };
  }
  const up = h >= 6; // no holiday, season or exam talk at 3 a.m.
  const day = up && DAYS.find(([m, a, b, k]) => p.m === m && p.d >= a && p.d <= b && !(__BRAND__ && k === 'say.hi.birthday')); // a client's app has its own birthday
  if (day) return { key: day[3], vars, emoji: day[4] };
  const term = up ? termDay(dateInput(now), terms, school) : null;
  if (term && term[0] !== 'say.hi.exams') return { key: term[0], vars, emoji: term[1] };
  const done = today.filter((x) => x.e <= now), ahead = today.find((x) => x.b > now);
  if (done.length && !today.some((x) => x.b <= now && x.e > now) && h < 22) {
    if (ahead) return { key: 'say.hi.gap', vars: { name, time: time(ahead.b) }, emoji: 'hot_beverage_3d' };
    if (done.some((x) => now - x.e <= 3 * 3600)) return { key: 'say.hi.done', vars, emoji: 'partying_face_3d' };
  }
  if (up && p.m === 11 && p.d >= 25) return { key: 'say.hi.newYearWeek', vars, emoji: 'party_popper_3d' };
  if (term) return { key: term[0], vars, emoji: term[1] };
  if (lastOpen && now - lastOpen >= AWAY) return { key: 'say.hi.back', vars, emoji: 'blue_heart_3d' };
  if (p.wd === 1 && h >= 6 && h < 12) return { key: 'say.hi.monday', vars, emoji: 'rocket_3d' };
  if (p.wd === 5 && h >= 17) return { key: 'say.hi.friday', vars, emoji: 'party_popper_3d' };
  if ((p.wd === 6 || p.wd === 0) && h >= 9 && h < 22) return { key: 'say.hi.weekend', vars, emoji: 'popcorn_3d' };
  return h < 5 ? { key: 'say.hi.late', vars, emoji: 'crescent_moon_3d' }
    : h < 8 ? { key: 'say.hi.early', vars, emoji: 'hot_beverage_3d' }
    : h < 12 ? { key: 'say.hi.morning', vars, emoji: 'sparkles_3d' }
    : h < 18 ? { key: 'say.hi.day', vars, emoji: 'waving_hand_3d_default' }
    : h < 22 ? { key: 'say.hi.evening', vars, emoji: 'partying_face_3d' }
    : { key: 'say.hi.night', vars, emoji: 'crescent_moon_3d' };
}

const get = (k: string): number | null => { try { return Number(localStorage.getItem(k)) || null; } catch { return null; } };
const put = (k: string, v: number) => { try { localStorage.setItem(k, String(v)); } catch { /* private mode: greet every time */ } };

/** True the first time it's asked about this key on this phone (a greeting said once). */
export function once(k: string): boolean { if (get(k)) return false; put(k, 1); return true; }
/** Whether `once` has had this key on this phone (asked without marking it). */
export const seen = (k: string): boolean => !!get(k);

let prevOpen: number | null | undefined; // the launch before this one, read once per launch

/** Records this launch (every launch, a deep link's too) and keeps the one before it for the absence check. */
export function opened(now: number): void {
  if (prevOpen !== undefined) return;
  prevOpen = get('kb-open');
  put('kb-open', now);
}

/** This phone has opened the app before this launch (asked after `opened`). */
export const returning = (): boolean => !!prevOpen;

/** pickHi with the launch before this one and the last greeting kept on the phone. */
export function hiNow(now: number, name: string, next: Next | null, time: (ts: number) => string, today?: Slot[], terms?: Terms, school?: string): Hi | null {
  opened(now);
  const hi = pickHi(now, name, next, prevOpen ?? null, get('kb-hi'), time, today, terms, school);
  if (hi) put('kb-hi', now);
  return hi;
}
