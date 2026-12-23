import { expect, it } from 'vitest';
import type { EventCard } from './api';
import { calendarUrl } from './calendar';
import { telegramAppLink } from './links';

const event = (endsAt: number | null = null) => ({
  id: 42, title: 'Research & design #1 + Q&A', place: 'Hall A / B', org: { name: 'Example Club' },
  startsAt: Date.parse('2026-12-31T21:00:00Z') / 1000, endsAt,
}) as EventCard;

it('encodes calendar text without letting punctuation create extra parameters', () => {
  const url = new URL(calendarUrl(event()));
  expect(url.origin + url.pathname).toBe('https://calendar.google.com/calendar/render');
  expect(Object.fromEntries(url.searchParams)).toEqual({
    action: 'TEMPLATE', text: 'Research & design #1 + Q&A', location: 'Hall A / B',
    details: `Example Club\n${telegramAppLink('ev_42')}`, dates: '20261231T210000Z/20270101T030000Z',
  });
  expect(url.hash).toBe('');
});

it('uses an explicit end instead of the six-hour default, including multi-day events', () => {
  const url = new URL(calendarUrl(event(Date.parse('2027-01-02T09:30:00Z') / 1000)));
  expect(url.searchParams.get('dates')).toBe('20261231T210000Z/20270102T093000Z');
});
