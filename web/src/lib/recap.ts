// The semester recap: my own facts first, then the campus's where mine are few, each a light line. The server counts what
// it knows (logic/recap.py), the phone counts the classes from the week it already holds. Kept nowhere.
import { rowsFor, span } from './academic';
import type { ClassItem } from './api/types';
import { call } from './api/client';
import { classesOn, joinClasses, myCalendar } from './classes';
import { i18n } from './i18n/index.svelte';
import { factLine, KK_DAYS, type Fact } from './i18n/recap';
import { data, loadSchedule } from './state/data.svelte';
import { session } from './state/session.svelte';
import { at, dateInput, nowTs, weekday } from './time';

type Mine = 'no' | 'clubs' | 'events' | 'friends' | 'days' | 'chess' | 'chessWins' | 'posts';
type Campus = 'students' | 'friendships' | 'events' | 'checkins' | 'memberships' | 'posts';
/** GET /api/recap: a fact I don't have, or a campus count with no crowd behind it, is absent */
export type RecapFacts = { mine: Partial<Record<Mine, number>>; campus: Partial<Record<Campus, number>> };
export type ClassFacts = {
  classes: number; hours: number;                       // the whole semester's, days off left out
  day: { weekday: number; classes: number };            // the heaviest weekday (1 = Monday) and its classes
  room: { name: string; hours: number } | null;
  early: { time: string; mornings: number };            // the earliest start and how many days began with it
};
/** key: the fact; own: mine, not the campus's; value: the big thing on its page; line: its words */
export type Page = { key: Fact; own: boolean; value: string | number; line: string };

const secs = (c: ClassItem): number => { const [a, b] = [c.begins, c.ends].map((x) => { const [h, m] = x.split(':').map(Number); return h * 3600 + m * 60; }); return b - a; };
const top = <K>(m: Map<K, number>): [K, number] | undefined => [...m].sort((a, b) => b[1] - a[1])[0];

/** The last finished term's classes by the week I have now and my own calendar; null without one, and once the next
 *  term's classes begin. shortcut: a week isn't dated, so next term's, saved in the break, would be counted as this one's;
 *  close the recap by then (`admin recap off`) or keep the week's date */
export function classFacts(week: ClassItem[], today = dateInput(nowTs())): ClassFacts | null {
  const [terms, ise] = myCalendar(), list = joinClasses(week);
  const term = terms.filter((x) => x.key !== 'summer').map((x) => rowsFor(x.rows, ise).find((r) => r.key === 'study'))
    .filter((r) => r && span(r)[0] <= today).at(-1);
  if (!term || span(term)[1] >= today) return null;
  const [from, to] = span(term).map((d) => Date.parse(d) / 864e5);
  const rooms = new Map<string, number>(), firsts: string[] = [];
  let classes = 0, total = 0;
  for (let d = from; d <= to; d++) {
    const on = classesOn(list, d);
    if (on.length) firsts.push(on[0].c.begins);
    for (const { c } of on) {
      classes++; total += secs(c);
      if (c.room && /\d/.test(c.room)) rooms.set(c.room, (rooms.get(c.room) ?? 0) + secs(c)); // "online" is no room
    }
  }
  if (!classes) return null;
  const days = new Map<number, number>();
  for (const c of list) days.set(c.weekday, (days.get(c.weekday) ?? 0) + 1e6 + secs(c)); // by how many classes, then by how long
  const heavy = top(days)![0], room = top(rooms), time = firsts.reduce((a, b) => (b.padStart(5, '0') < a.padStart(5, '0') ? b : a));
  const hours = (s: number) => Math.max(1, Math.round(s / 3600));
  return { classes, hours: hours(total), day: { weekday: heavy, classes: list.filter((c) => c.weekday === heavy).length },
    room: room ? { name: room[0], hours: hours(room[1]) } : null, early: { time, mornings: firsts.filter((x) => x === time).length } };
}

// the page's big word and the picture's, so Kazakh has its own names (KK_DAYS)
const dayName = (wd: number): string => (i18n.lang === 'kk' ? KK_DAYS[wd - 1] : weekday(at(2026, 5, wd, 12))); // June 1, 2026 is a Monday

const SHORT = 5; // a story shorter than this is filled up with the campus's facts

/** The pages in order. seed: whose it is (my id): it picks each line's variant, so friends' recaps differ and mine stays. */
export function story({ mine, campus }: RecapFacts, cl: ClassFacts | null, seed: number): Page[] {
  const page = (own: boolean) => (key: Fact, n: number | undefined, vars: Record<string, string | number> = {}, value: string | number = n!): Page[] =>
    (n ? [{ key, own, value, line: factLine(key, seed + key.length, n, vars) }] : []);
  const my = page(true), all = page(false);
  const own = [
    ...my('no', mine.no),
    ...(cl ? [
      ...my('classes', cl.classes, { h: cl.hours }),
      ...my('day', cl.day.classes > 1 ? cl.day.classes : 0, { day: dayName(cl.day.weekday) }, dayName(cl.day.weekday)),
      ...(cl.room ? my('room', cl.room.hours, { room: cl.room.name }, cl.room.name) : []),
      ...(parseInt(cl.early.time) < 10 ? my('early', cl.early.mornings, { time: cl.early.time }, cl.early.time) : []), // a first class at noon is no early start
    ] : []),
    ...my('clubs', mine.clubs), ...my('events', mine.events), ...my('friends', mine.friends),
    ...my('days', mine.days! >= 10 ? mine.days : 0), // "getting serious" of two days would mock
    ...(mine.chessWins! * 2 > mine.chess! ? // more won than not: "1 of 15" would mock
      my('chessWins', mine.chessWins, { games: mine.chess! }) : my('chess', mine.chess)),
    ...my('posts', mine.posts),
  ];
  const rest = [
    ...all('all.students', campus.students), ...all('all.checkins', campus.checkins), ...all('all.friendships', campus.friendships),
    ...all('all.memberships', campus.memberships), ...all('all.posts', campus.posts), ...all('all.events', campus.events),
  ];
  return [...own, ...rest.slice(0, Math.max(0, SHORT - own.length))];
}

export async function loadRecap(): Promise<Page[]> {
  const [facts] = await Promise.all([call<RecapFacts>('GET', '/recap'), session.me?.student && !data.scheduleReady ? loadSchedule(true) : null]);
  return story(facts, session.me?.student ? classFacts(data.schedule) : null, session.me!.id);
}
