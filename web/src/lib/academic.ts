// KBTU's academic calendar for 2026-2027, bachelor's: the owner's PDF, approved by the Academic
// Council on 23 April 2026. `at`: Almaty days, 'from/to', one day, or '/to' for "until". `who`: whom a row is for when
// it isn't everyone (the PDF's ISE cells, a year of study, SITE). Names: i18n 'acad.<key>'. A new year: a new PDF, new rows.
import { t } from './i18n/index.svelte';
import { dateInput, dayRange, nowTs } from './time';
// the rows themselves: academic.json, which the server's assistant reads too (its "current week" and exam dates)
import cal from './academic.json';

export type Row = { key: string; at: string; who?: 'ise' | 'y1' | 'y12' | 'y24' | 'site' };
export type Terms = { key: 'fall' | 'spring' | 'summer'; rows: Row[] }[];

export const TERMS = cal.TERMS as Terms;

// The master's calendar 2026-2027 (scientific-pedagogical and profile), the same council's: a student ID with the
// letter M (26MD0335) gets it, any other letter the bachelor's above (as server core.course_cap reads the letter).
// ponytail: MBA has a calendar of its own we don't have, and its ID letter is unknown; add it here when both are known.
export const MASTER = cal.MASTER as Terms;

/** the signed-in student's calendar by their ID's letter */
export const termsOf = (sid?: string | null): Terms => (/^\d{2}M/.test(sid ?? '') ? MASTER : TERMS);

/** classes on these days are held online, asynchronously (the PDF's footnote) */
export const ONLINE: string[] = cal.ONLINE;

/** no classes in rooms that day: a holiday, or a day whose classes are online and asynchronous (else the
 * app shows a class "now" on a day off). Both calendars have the same days off (a test holds it), so the
 * timetable keeps the default. */
export const noClasses = (day: string, terms: Terms = TERMS): boolean =>
  [...ONLINE, ...terms.flatMap((x) => x.rows.filter((r) => r.key === 'holiday' && !r.who).map((r) => r.at))]
    .some((at) => { const [a, b = a] = at.split('/'); return a <= day && day <= b; });

/** a term's rows for this student: ISE's own where it has them, else everyone's */
const rowsFor = (rows: Row[], ise: boolean): Row[] =>
  rows.filter((r) => r.who === 'ise' ? ise : !r.who && !(ise && rows.some((x) => x.who === 'ise' && x.key === r.key)));

/** the weekly timetable runs on this day: it is within a term's "Classes" row (ISE's own where it has one). The
 *  one rule for turning the week into dates; the server's twin is assistant.has_classes */
export const teaching = (day: string, terms: Terms = TERMS, ise = false): boolean =>
  terms.some((x) => {
    const r = rowsFor(x.rows, ise).find((r) => r.key === 'study');
    if (!r) return false;
    const [a, b] = span(r);
    return a <= day && day <= b;
  });

/** first and last day of a row (both the deadline for "until") */
export const span = (r: Row): [string, string] => { const [a, b = a] = r.at.split('/'); return [a || b, b]; };
// a day off by its name: the dates are fixed by the Labour Code
// (art. 84), so a list beats an API that missed Christmas; a day KBTU moved stays "Day off"
const HOLIDAYS: Record<string, string> = { '01-01': 'newYear', '01-07': 'christmas', '03-08': 'women', '03-21': 'nauryz', '03-22': 'nauryz',
  '05-01': 'unity', '05-07': 'defender', '05-09': 'victory', '07-06': 'capital', '08-30': 'constitution', '10-25': 'republic', '12-16': 'independence' };
export const nameOf = (r: Row): string => {
  const h = r.key === 'holiday' && HOLIDAYS[span(r)[0].slice(5)];
  return h ? t(`hol.${h}` as 'hol.republic') : t(`acad.${r.key}` as 'acad.midterm');
};
export function whenOf(r: Row): string { const [a, b] = span(r); return r.at.startsWith('/') ? t('acad.until', { date: dayRange(b, b) }) : dayRange(a, b); }
/** what is on now or comes next for this student, past the long teaching period: the line under the row in Me */
export const nextUp = (today = dateInput(nowTs()), terms: Terms = TERMS, ise = false): Row | undefined =>
  terms.flatMap((x) => rowsFor(x.rows, ise)).filter((r) => r.key !== 'study' && span(r)[1] >= today).sort((a, b) => span(a)[0].localeCompare(span(b)[0]))[0];

const days = (a: string, b: string): number => (Date.parse(b) - Date.parse(a)) / 864e5;
/** Where today is in a fall or spring term, for the strip in Me: teaching weeks (Monday to Sunday, week 1 holds the first
 *  day of "study"), the midterm weeks, how many weeks to the exams; from the first day of study to the last day of exams. */
export function semester(today = dateInput(nowTs()), terms: Terms = TERMS, ise = false) {
  for (const x of terms) {
    if (x.key === 'summer') continue;
    const row = (k: string) => rowsFor(x.rows, ise).find((r) => r.key === k);
    const study = row('study'), exams = row('exams'), mid = row('midterm');
    if (!study || !exams || !mid) continue;
    const [a, b] = span(study), [ea, eb] = span(exams), [ma, mb] = span(mid);
    if (today < a || today > eb) continue;
    const mon = (Date.parse(a) / 864e5 - (new Date(a).getUTCDay() + 6) % 7) * 864e5; // the Monday of the first week
    const wk = (d: string) => Math.floor((Date.parse(d) - mon) / 864e5 / 7) + 1, weeks = wk(b);
    // whole weeks left: the weekend before the exams already says "exams"
    return { week: Math.min(weeks, wk(today)), weeks, mid: [wk(ma), wk(mb)] as [number, number], over: today > b, exams: today >= ea,
      toExams: Math.max(0, Math.floor(days(today, ea) / 7)), start: a };
  }
  return null;
}

/** The exam season, from the week before the exams to the last FX day: the Afisha's top is the student's day then, not
 *  events (Dec 8: no events and a 35% drop as the exams began). Its exams row, for the line, or null. Over once the
 *  student's next classes begin (ISE's do before everyone's FX days end). */
export function examSeason(today = dateInput(nowTs()), terms: Terms = TERMS, ise = false): Row | null {
  for (const x of terms) {
    const mine = rowsFor(x.rows, ise), ex = mine.find((r) => r.key === 'exams'), fx = mine.find((r) => r.key === 'fx');
    if (!ex || today > span(ex)[1] && teaching(today, terms, ise)) continue;
    const from = new Date(Date.parse(span(ex)[0]) - 7 * 864e5).toISOString().slice(0, 10), to = span(fx ?? ex)[1];
    if (from <= today && today <= to) return ex;
  }
  return null;
}

// KBTU's psychological service: its Microsoft Bookings page, no sign-in (Me, and quietly under "Delete account")
export const PSYCHOLOGIST = 'https://outlook.office365.com/book/Bookings7@kbtu.kz/';

/** the first three weeks of a fall or spring term: Studio asks a closed club to open recruitment */
export const termJustStarted = (now = nowTs()): boolean =>
  TERMS.some((x) => x.key !== 'summer' && x.rows.some((r) => r.key === 'study' && !r.who && span(r)[0] <= dateInput(now) && span(r)[0] >= dateInput(now - 21 * 86400)));
