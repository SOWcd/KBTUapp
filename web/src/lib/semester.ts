// The academic calendar's parts the first screen doesn't need (lib/academic has the rest): Me's strip and its next date,
// the rows' names, Studio's "the term has just begun". Kept apart so they never weigh on the start.
import { t } from './i18n/index.svelte';
import { rowsFor, span, TERMS, type Row, type Terms } from './academic';
import { dateInput, nowTs } from './time';

// a day off by its name: the dates are fixed by the Labour Code
// (art. 84), so a list beats an API that missed Christmas; a day KBTU moved stays "Day off"
const HOLIDAYS: Record<string, string> = { '01-01': 'newYear', '01-07': 'christmas', '03-08': 'women', '03-21': 'nauryz', '03-22': 'nauryz',
  '05-01': 'unity', '05-07': 'defender', '05-09': 'victory', '07-06': 'capital', '08-30': 'constitution', '10-25': 'republic', '12-16': 'independence' };
export const nameOf = (r: Row): string => {
  const h = r.key === 'holiday' && HOLIDAYS[span(r)[0].slice(5)];
  return h ? t(`hol.${h}` as 'hol.republic') : t(`acad.${r.key}` as 'acad.midterm');
};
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

/** the first three weeks of a fall or spring term: Studio asks a closed club to open recruitment */
export const termJustStarted = (now = nowTs()): boolean =>
  TERMS.some((x) => x.key !== 'summer' && x.rows.some((r) => r.key === 'study' && !r.who && span(r)[0] <= dateInput(now) && span(r)[0] >= dateInput(now - 21 * 86400)));
