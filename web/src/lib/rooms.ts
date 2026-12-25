// The map's "free now": a room's classes by the university's timetable (server/tools/rooms.py, /api/map/rooms), read
// in Kazakhstan time whatever the phone's zone. By the timetable only: a room can still be taken.
import { examSeason, MASTER, noClasses, rowsFor, span, teaching, TERMS, type Terms } from './academic';
import { dateInput, parts } from './time';

/** A room's busy hours by weekday ("1" Monday … "6" Saturday): [9, 10] is 09:00-11:00 */
export type RoomWeek = Record<string, number[]>;
/** free or busy now, and until which hour (null: no more classes today) */
type RoomNow = { free: boolean; until: number | null };

// ponytail: whole hours, the scrape's grid (a 9:00 class shows busy 9:00-10:00, though the bell rings at 9:50); minutes
// when our own timetable scrape lands
// a room is anyone's: ISE and the master's teach and sit exams on days of their own
const CALENDARS: [Terms, boolean][] = [[TERMS, false], [TERMS, true], [MASTER, false]];
// summer has its FX days and no exams row, so examSeason passes it by
const retakes = (day: string, terms: Terms, ise: boolean) => terms.some((x) => rowsFor(x.rows, ise).some((r) => r.key === 'fx' && span(r)[0] <= day && day <= span(r)[1]));
const inUse = (day: string) => CALENDARS.some((c) => teaching(day, ...c) || !!examSeason(day, ...c) || retakes(day, ...c));

export function roomNow(week: RoomWeek, ts: number): RoomNow {
  const { wd, h } = parts(ts);
  // Sunday, a day off, between terms and outside 08:00-22:00: no classes, everything is free. The exam weeks keep the
  // timetable's hours: exams take rooms too, and nothing tells which
  const day = dateInput(ts), off = wd === 0 || noClasses(day) || !inUse(day);
  const hours = off ? [] : (week[String(wd)] ?? []).filter((x) => x >= 8 && x < 22);
  if (hours.includes(h)) {
    let e = h + 1;
    while (hours.includes(e)) e++;
    return { free: false, until: e };
  }
  const next = hours.filter((x) => x > h).sort((a, b) => a - b)[0];
  return { free: true, until: next ?? null };
}
