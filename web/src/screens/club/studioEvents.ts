import type { EventCard } from '../../lib/api';
import { endOf } from '../../lib/eventTime';

// Keep the archive newest first, with cancelled events reachable after all finished events.
export function splitStudioEvents(events: EventCard[], now: number) {
  const upcoming: EventCard[] = [], drafts: EventCard[] = [], past: EventCard[] = [], cancelled: EventCard[] = [];
  for (const e of events) {
    if (e.status === 'draft') drafts.push(e);
    else if (e.status === 'cancelled') cancelled.push(e);
    else if (endOf(e) <= now) past.push(e);
    else upcoming.push(e);
  }
  past.reverse();
  past.push(...cancelled);
  return { upcoming, drafts, past };
}
