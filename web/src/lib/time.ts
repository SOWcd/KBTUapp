// Kazakhstan time. The whole country is UTC+5 since March 2024 (no DST). We use a fixed offset
// instead of 'Asia/Almaty': phones with old tz databases still think Almaty is UTC+6 and would
// show every event an hour late. If the law changes again, change OFFSET here and on the server.
import { i18n, t } from './i18n/index.svelte';

export const OFFSET = 5 * 3600;
const DAY = 86400;

// A phone clock set wrong must not end an event early (the ticket gone at the door): our server's clock, from its replies'
// Date header (lib/api/client.ts), in whole minutes, kept for a launch without the network
const SKEW = 'kb-clock-skew';
let skew = 0;
try { skew = Number(localStorage.getItem(SKEW)) || 0; } catch { /* no storage: the phone's clock */ }
export function serverDate(date: string | null): void {
  const off = Math.round((Date.parse(date ?? '') - Date.now()) / 60_000) * 60_000;
  if (!Number.isFinite(off) || off === skew) return;
  skew = off;
  try { localStorage.setItem(SKEW, String(off)); } catch { /* blocked */ }
}

/** Seconds since epoch, UTC, by the server's clock. */
export const nowTs = (): number => Math.floor((Date.now() + skew) / 1000);

/** Local calendar day number (days since epoch in Kazakhstan time). */
export const dayNo = (ts: number): number => Math.floor((ts + OFFSET) / DAY);
/** Local wall-clock parts. */
export function parts(ts: number) {
  const d = new Date((ts + OFFSET) * 1000);
  return { y: d.getUTCFullYear(), m: d.getUTCMonth(), d: d.getUTCDate(), wd: d.getUTCDay(), h: d.getUTCHours(), min: d.getUTCMinutes() };
}
const p2 = (n: number) => (n < 10 ? '0' : '') + n;
/** Value for <input type="date">: 2026-10-03 in Kazakhstan time. */
export const dateInput = (ts: number): string => { const p = parts(ts); return `${p.y}-${p2(p.m + 1)}-${p2(p.d)}`; };
/** Timestamp from date and time inputs; NaN when either is incomplete or outside the calendar. */
export function fromInputs(date: string, hm: string): number {
  if (!/^\d{4}-\d\d-\d\d$/.test(date) || !/^\d\d:\d\d$/.test(hm)) return NaN;
  const [y, mo, d] = date.split('-').map(Number), [h, mi] = hm.split(':').map(Number);
  const ts = at(y, mo - 1, d, h, mi), p = parts(ts);
  return p.y === y && p.m === mo - 1 && p.d === d && p.h === h && p.min === mi ? ts : NaN;
}

/** UTC timestamp for a local date and time. */
export function at(y: number, m: number, d: number, h = 0, min = 0): number {
  return Date.UTC(y, m, d, h, min) / 1000 - OFFSET;
}

const LOCALE = { ru: 'ru-RU', kk: 'kk-KZ', en: 'en-GB' } as const;
const cache = new Map<string, Intl.DateTimeFormat>();
function formatter(opts: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  const key = i18n.lang + JSON.stringify(opts);
  let f = cache.get(key);
  if (!f) cache.set(key, (f = new Intl.DateTimeFormat(LOCALE[i18n.lang], { ...opts, timeZone: 'UTC' })));
  return f;
}
function fmt(opts: Intl.DateTimeFormatOptions, ts: number): string {
  // shifted date + UTC formatting = Kazakhstan wall clock, whatever the phone's zone or tz database
  return formatter(opts).format(new Date((ts + OFFSET) * 1000)).replace(/\.(?=\s|,|$)/g, '');
}

/** 18:00 */
export const time = (ts: number): string => { const p = parts(ts); return p2(p.h) + ':' + p2(p.min); };
/** An interview slot's time; an open window (longer than the form's interviews) as its whole span. */
export const slotTime = (s: { startsAt: number; minutes: number }): string => time(s.startsAt) + (s.minutes > 45 ? '–' + time(s.startsAt + s.minutes * 60) : '');
/** Short weekday in the UI language (Fri). */
export const weekdayShort = (ts: number): string => fmt({ weekday: 'short' }, ts);
/** Full weekday in the UI language (Friday). */
export const weekday = (ts: number): string => fmt({ weekday: 'long' }, ts);
/** Day and month (3 October). */
export const dayMonth = (ts: number): string => fmt({ day: 'numeric', month: 'long' }, ts);
/** Calendar days 'YYYY-MM-DD' as "12–24 October" or "31 August – 4 September"; one day when from = to. */
export function dayRange(from: string, to: string, month: 'long' | 'short' = 'long'): string {
  const f = formatter({ day: 'numeric', month }), a = new Date(from + 'T00:00:00Z');
  return (from === to ? f.format(a) : f.formatRange(a, new Date(to + 'T00:00:00Z'))).replace(/\.(?=\s|,|$)/g, '');
}
/** An event longer than a day: its end has its own date (the editor's end date). Up to 24 h is one evening or night. */
export const multiDay = (start: number, end: number | null): end is number => end != null && end - start > DAY;
/** A multi-day event's days, short: "2–12 Nov". */
export const daySpan = (start: number, end: number): string => dayRange(dateInput(start), dateInput(end), 'short');
/** An event's end as a time to show: '' without one, and for days of it whose last day has no time (the editor stores
 *  that as 23:59; shown, it read as "until midnight": a club's question). */
export const endTime = (start: number, end?: number | null): string => (end && !(multiDay(start, end) && time(end) === '23:59') ? time(end) : '');
/** Day and short month (3 Oct). */
export const dayMonthShort = (ts: number): string => fmt({ day: 'numeric', month: 'short' }, ts);

/** Today · Tomorrow · Fri, 3 Oct */
export function relDay(ts: number, now = nowTs()): string {
  const diff = dayNo(ts) - dayNo(now);
  if (diff === 0) return t('common.today');
  if (diff === 1) return t('common.tomorrow');
  return weekdayShort(ts) + ', ' + dayMonthShort(ts);
}

/** When a post was written: "just now", "5 min ago", "3 h ago" (today), "yesterday", then the date. */
/** "October" (standalone, capitalized) in the app's language. */
/** "Oct 2025": a month of a year, for spans like a role's (person.past) */
export const monthYear = (ts: number): string => fmt({ month: 'short', year: 'numeric' }, ts).replace(/\s*\u0433\.$/, '');
export function monthName(ts: number): string { const m = fmt({ month: 'long' }, ts); return m.charAt(0).toUpperCase() + m.slice(1); }

export function ago(ts: number, now = nowTs()): string {
  const s = now - ts;
  if (s < 60) return t('time.now');
  if (s < 3600) return t('time.min', { n: Math.floor(s / 60) });
  if (dayNo(ts) === dayNo(now)) return t('time.h', { n: Math.floor(s / 3600) });
  if (dayNo(ts) === dayNo(now) - 1) return t('time.yesterday');
  return dayMonth(ts);
}

/** How soon, in words, for a countdown: "now", "in 20 min", "in 3 h" (today), "tomorrow", "Fri, 24 Oct". */
export function soon(ts: number, now = nowTs()): string {
  const s = ts - now;
  if (s <= 0) return t('soon.now');
  if (s < 3600) return t('cap.inMin', { n: Math.ceil(s / 60) });
  if (dayNo(ts) === dayNo(now)) return t('soon.h', { n: Math.floor(s / 3600) });
  return dayNo(ts) - dayNo(now) === 1 ? t('common.tomorrow').toLowerCase() : relDay(ts, now);
}

/** "Today · 18:00" — the usual event line. */
export const whenLine = (ts: number, now = nowTs()): string => relDay(ts, now) + ' · ' + time(ts);

/** 10 min · 1 h · 1 h 20 min */
export function duration(seconds: number): string {
  const all = Math.max(0, Math.round(seconds / 60)), h = Math.floor(all / 60), m = all % 60;
  return h === 0 ? t('dur.min', { n: m }) : m === 0 ? t('dur.h', { h }) : t('dur.hm', { h, m });
}

/** 02:14:32 countdown; negative becomes 00:00:00. */
export function countdown(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return p2(Math.floor(s / 3600)) + ':' + p2(Math.floor((s % 3600) / 60)) + ':' + p2(s % 60);
}
