import type { EventCard, Org, OrgRef } from './api';
import { t, tn } from './i18n/index.svelte';
import { dayMonth, dayMonthShort, nowTs, time, weekdayShort } from './time';

/** Whole days until a round closes, 1 at the least. */
const daysLeft = (closesAt: number) => Math.max(1, Math.ceil((closesAt - nowTs()) / 86400));
/** A round's deadline in words: the days in the last three, else the date. */
export const roundDue = (closesAt: number) => (daysLeft(closesAt) <= 3 ? tn('clubs.daysLeft', daysLeft(closesAt)) : t('clubs.until', { when: dayMonth(closesAt) }));

/** Each club's soonest published event still ahead, in start order. */
export function soonByOrg(events: EventCard[], now = nowTs()): Map<number, EventCard> {
  const m = new Map<number, EventCard>();
  for (const e of [...events].sort((a, b) => a.startsAt - b.startsAt))
    if (e.status === 'published' && e.startsAt > now && !m.has(e.org.id)) m.set(e.org.id, e);
  return m;
}
/** When it starts, short: the weekday within six days, else the date. */
export const soonWhen = (e: EventCard) => `${e.startsAt - nowTs() < 6 * 86400 ? weekdayShort(e.startsAt) : dayMonthShort(e.startsAt)} ${time(e.startsAt)}`;
/** What's next at each club, as one line. */
export const nextLines = (soon: Map<number, EventCard>) => new Map([...soon].map(([id, e]) => [id, `${soonWhen(e)} · ${e.title}`]));
/** KBTU's own official service (an office: the psychological service, DMP), not a student club: its own mark. */
export const service = (o?: Pick<OrgRef, 'kind' | 'official'> | null) => !!o && o.kind === 'office' && o.official;
/** An initiative at the Ascent's top: its line says it's waiting for DMP. */
export const waitsDmp = (o: Org) => !!o.top && !o.official;
/** A club row's line: waiting for DMP, what's next, or its member count. */
export function clubSub(o: Org, next: Map<number, string>): string {
  if (waitsDmp(o)) return t('clubs.awaitsDmp');
  return next.get(o.id) ?? (o.members ? tn('club.members', o.members) : '');
}
