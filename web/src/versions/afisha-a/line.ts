// The Afisha as one line of time: every event stands on it once, at its own hour, between my classes of that day.
// Pure: the events held, a day's classes (lib/classes classesOn) and the clock in; the days to draw out.
import type { ClassItem, EventCard } from '../../lib/api';
import { dayNo } from '../../lib/time';
import { endOf } from '../../lib/eventTime';

export type Slot = { c: ClassItem; b: number; e: number };
type Ev = Pick<EventCard, 'startsAt' | 'endsAt' | 'status' | 'my'>;
export type Item<E> =
  | { k: 'class'; at: number; s: Slot }
  | { k: 'gap'; at: number; len: number }   // a free window between two classes, 45 min or longer
  | { k: 'event'; at: number; e: E; clash: ClassItem | null }; // clash: my class it runs over
export type Day<E> = { d: number; items: Item<E>[] };

export const WEEK = 7;      // days drawn in full; later events are one line each
export const STRIP = 14;    // days in the strip at the top
const GAP = 45 * 60;
const TALK = 90 * 60;       // an event with no end is taken as this long when looking for a clash
const DAY = 86400;
const ORDER = { class: 0, gap: 1, event: 2 };

export const mine = (e: Ev): boolean => e.my?.status === 'going' || e.my?.status === 'hold' || e.my?.status === 'waitlist';

export function build<E extends Ev>(events: E[], classes: (d: number) => Slot[], now: number) {
  const today = dayNo(now);
  const on = events.filter((e) => e.status !== 'draft' && endOf(e) > now).sort((a, b) => a.startsAt - b.startsAt);
  const dayOf = (e: E) => Math.max(today, dayNo(e.startsAt)); // one that began on an earlier day stands on today
  const days: Day<E>[] = [];
  for (let d = today; d < today + WEEK; d++) {
    const evs = on.filter((e) => dayOf(e) === d);
    if (d !== today && !evs.length) continue; // a day with classes alone is My week's, not the Afisha's
    const slots = classes(d).filter((s) => s.e > now);
    const items: Item<E>[] = slots.map((s) => ({ k: 'class', at: s.b, s }));
    slots.slice(1).forEach((s, i) => {
      const from = Math.max(slots[i].e, now);
      if (s.b - from >= GAP) items.push({ k: 'gap', at: slots[i].e, len: s.b - from });
    });
    for (const e of evs) {
      const end = e.endsAt ?? e.startsAt + TALK;
      const hit = end - e.startsAt > DAY ? undefined : slots.find((s) => s.b < end && s.e > e.startsAt);
      items.push({ k: 'event', at: e.startsAt, e, clash: hit?.c ?? null });
    }
    items.sort((a, b) => a.at - b.at || ORDER[a.k] - ORDER[b.k]);
    if (items.length) days.push({ d, items });
  }
  const strip = Array.from({ length: STRIP }, (_, i) => {
    const evs = on.filter((e) => dayOf(e) === today + i);
    return { d: today + i, n: evs.length, mine: evs.some(mine) };
  });
  return { days, later: on.filter((e) => dayOf(e) >= today + WEEK), strip };
}
