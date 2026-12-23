import { expect, it } from 'vitest';
import type { EventCard } from '../../lib/api';
import { splitStudioEvents } from './studioEvents';

const event = (id: number, status: EventCard['status'], startsAt: number, endsAt: number | null = null) =>
  ({ id, status, startsAt, endsAt } as EventCard);

it('counts one live upcoming event and keeps a cancelled upcoming event at the end of Past', () => {
  const live = event(1, 'published', 200), cancelled = event(2, 'cancelled', 150);
  expect(splitStudioEvents([cancelled, live], 100)).toEqual({ upcoming: [live], drafts: [], past: [cancelled] });
});

it('keeps drafts separate and finished events newest first before all cancellations, without mutating the source', () => {
  const old = event(1, 'published', 10, 20), recent = event(2, 'published', 30, 100);
  const cancelledPast = event(3, 'cancelled', 40, 50), cancelledFuture = event(4, 'cancelled', 200);
  const draft = event(5, 'draft', 10, 20), running = event(6, 'published', 90);
  const source = [old, recent, cancelledPast, cancelledFuture, draft, running];
  const before = [...source];
  expect(splitStudioEvents(source, 100)).toEqual({ upcoming: [running], drafts: [draft],
    past: [recent, old, cancelledPast, cancelledFuture] });
  expect(source).toEqual(before);
});
