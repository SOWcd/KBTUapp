// The Clubs tab's orderings: the Student Government first, then the biggest (members, then followers),
// a club nobody's in or follows last; and the search both lists share.
import type { EventCard, Org, OrgRef } from './api';
import { hit as match, namesOf } from './search';
import { t, tn } from './i18n/index.svelte';
import { dayMonth, dayMonthShort, nowTs, time, weekdayShort } from './time';

export const byWeight = (a: Org, b: Org) =>
  +!a.gov - +!b.gov || b.members - a.members || b.subscribers - a.subscribers || a.name.localeCompare(b.name);
// any of its names in any language, as the server's search (lib/search.ts)
export const hit = (o: OrgRef, q: string) => match(q, namesOf(o, 'name', 'abbr', 'short'));

/** Whole days until a round closes, 1 at the least. */
export const daysLeft = (closesAt: number) => Math.max(1, Math.ceil((closesAt - nowTs()) / 86400));
/** A round's deadline in words: the days in the last three, else the date. */
export const roundDue = (closesAt: number) => (daysLeft(closesAt) <= 3 ? tn('clubs.daysLeft', daysLeft(closesAt)) : t('clubs.until', { when: dayMonth(closesAt) }));

/** Each club's soonest event still ahead. */
export function soonByOrg(events: EventCard[]): Map<number, EventCard> {
  const m = new Map<number, EventCard>(), now = nowTs();
  for (const e of [...events].sort((a, b) => a.startsAt - b.startsAt))
    if (e.status !== 'cancelled' && e.startsAt > now && !m.has(e.org.id)) m.set(e.org.id, e);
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
/** A club row's line, about the club's life: waiting for DMP; what's next; its latest event of the last 30 days; its
 *  people. Never a count of followers; recruiting is said by the tab's badges and its Recruiting filter, in one voice. */
export function clubSub(o: Org, next: Map<number, string>): string {
  if (waitsDmp(o)) return t('clubs.awaitsDmp');
  return next.get(o.id) ?? (o.last ? `${weekdayShort(o.last.startsAt)}, ${dayMonthShort(o.last.startsAt)} · ${o.last.title}` : o.members ? tn('club.members', o.members) : '');
}
/** "Ali is in it" / "Ali and 3 more": my friends in a club. */
export const friendsIn = (o: Org) => (o.friendsN === 1 ? t('clubs.friendIn', { name: o.friends[0].name }) : t('clubs.friendsIn', { name: o.friends[0].name, n: o.friendsN - 1 }));
