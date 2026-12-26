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
export const rowsFor = (rows: Row[], ise: boolean): Row[] =>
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

/** the term `day` is in, "2027-spring": the last one whose timetable planning or classes, whichever is earlier, have begun.
 *  A saved week is that term's alone; the server's twin is assistant_campus.term_of */
export const termOf = (day: string, terms: Terms = TERMS, ise = false): string => {
  const all = terms.map((x) => ({ key: x.key, from: rowsFor(x.rows, ise).filter((r) => r.key === 'schedule' || r.key === 'study').map((r) => span(r)[0]).sort()[0] }));
  const x = all.filter((y) => y.from <= day).at(-1) ?? all[0];
  return `${x.from.slice(0, 4)}-${x.key}`;
};

/** first and last day of a row (both the deadline for "until") */
export const span = (r: Row): [string, string] => { const [a, b = a] = r.at.split('/'); return [a || b, b]; };
export function whenOf(r: Row): string { const [a, b] = span(r); return r.at.startsWith('/') ? t('acad.until', { date: dayRange(b, b) }) : dayRange(a, b); }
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
/** The finals' days: after the last day of classes (week 15 is over) to the last exam; never before (owner, Dec 25).
 *  A term with no exams row (summer) has none. */
export const finalsOn = (today = dateInput(nowTs()), terms: Terms = TERMS, ise = false): boolean =>
  terms.some((x) => {
    const mine = rowsFor(x.rows, ise), st = mine.find((r) => r.key === 'study'), ex = mine.find((r) => r.key === 'exams');
    return !!st && !!ex && span(st)[1] < today && today <= span(ex)[1];
  });

// KBTU's psychological service: its Microsoft Bookings page, no sign-in (Me, and quietly under "Delete account")
export const PSYCHOLOGIST = 'https://outlook.office365.com/book/Bookings7@kbtu.kz/';
