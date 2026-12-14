// A birth date typed as digits (BirthdaySheet): the dots come by themselves.

/** what was typed -> "DD.MM.YYYY" so far; a first digit that can only be a whole day (4-9) or month (2-9) gets its zero */
export function maskDate(raw: string): string {
  const ymd = /^(\d{4})-(\d\d)-(\d\d)$/.exec(raw.trim()); // a pasted ISO date
  // "1.5." typed with its own dots: a single digit before a separator is a whole day or month
  const got = ymd ? [ymd[3], ymd[2], ymd[1]] : raw.split(/\D+/);
  let d = got.map((p, i) => (i < 2 && i < got.length - 1 && p.length === 1 ? '0' + p : p)).join('');
  if (d[0] > '3') d = '0' + d;
  if (d.length > 2 && d[2] > '1') d = d.slice(0, 2) + '0' + d.slice(2);
  d = d.slice(0, 8);
  return [d.slice(0, 2), d.slice(2, 4), d.slice(4)].filter(Boolean).join('.');
}

/** "14.12.2008" -> "2008-12-14"; null while unfinished or for a day the calendar doesn't have (31.02) */
export function isoDate(text: string): string | null {
  const m = /^(\d\d)\.(\d\d)\.(\d{4})$/.exec(text);
  if (!m) return null;
  const iso = `${m[3]}-${m[2]}-${m[1]}`;
  const at = new Date(`${iso}T00:00:00Z`);
  return !Number.isNaN(+at) && at.toISOString().slice(0, 10) === iso ? iso : null;
}

/** whole years between two ISO dates */
export const ageOn = (born: string, today: string): number =>
  Number(today.slice(0, 4)) - Number(born.slice(0, 4)) - (today.slice(5) < born.slice(5) ? 1 : 0);
