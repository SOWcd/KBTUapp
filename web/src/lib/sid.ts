// A student ID as it is typed: what is wrong with it, said at once. The shape is the server's (core.STUDENT_ID).
export const SID = /^\d{2}(?:[A-Z]\d{5,7}|[A-Z]{2}\d{4,7})$/; // a master's 26MD1234 too
export type SidFlaw = 'cyr' | 'shape' | 'year' | 'long' | 'short';

/** null: fine, or still a good beginning. last: the latest intake there is, two digits (the server refuses a year ahead);
 *  left: the person has left the field, so a number that stops early is short. */
export function sidFlaw(typed: string, last: number, left: boolean): SidFlaw | null {
  const s = typed.trim().toUpperCase();
  if (!s) return null;
  if (/[\u0400-\u04FF]/.test(s)) return 'cyr';
  const m = s.match(/^(\d{0,2})([A-Z]{0,2})(\d*)$/);
  if (!m || (m[2] || m[3]) && m[1].length < 2 || m[3] && !m[2]) return 'shape';
  if (m[1].length === 2 && +m[1] > last) return 'year';
  if (m[3].length > 7) return 'long';
  return left && !SID.test(s) ? 'short' : null;
}
