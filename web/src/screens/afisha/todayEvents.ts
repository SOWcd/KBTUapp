import type { EventCard } from '../../lib/api';

type Slot<E> = { key: string; e?: E };

/** Read the complete held list, never DOM visibility or the gradually rendered days. The lazy Today screen's
 *  secondary lists offer only events with no other place on the screen, independent of request arrival order. */
export function remainingEvents<E extends Pick<EventCard, 'id'>>(
  events: E[], days: { items: Slot<E>[] }[], cards: Slot<E>[], tickets: E[],
): E[] {
  const placed = new Set(tickets.map((e) => e.id));
  for (const c of cards) if (c.e) placed.add(c.e.id);
  for (const d of days) for (const i of d.items) if (i.e) placed.add(i.e.id);
  return events.filter((e) => !placed.has(e.id));
}
