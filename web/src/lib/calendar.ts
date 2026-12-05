// "To calendar" on the ticket: Google Calendar's own new-event page on every phone, iPhone too (owner,
// Nov 27: our students live in Google Calendar; Apple's was the iPhone default before). It needs no file.
import { telegramAppLink } from './links';
import type { EventCard } from './api';
import { endOf } from './eventTime';

const utc = (ts: number) => new Date(ts * 1000).toISOString().replace(/[-:]|\.\d{3}/g, '');

export function calendarUrl(e: EventCard): string {
  const q = new URLSearchParams({ action: 'TEMPLATE', text: e.title, dates: `${utc(e.startsAt)}/${utc(endOf(e))}`, location: e.place,
    details: `${e.org.name}\n${telegramAppLink(`ev_${e.id}`)}` });
  return 'https://calendar.google.com/calendar/render?' + q;
}
