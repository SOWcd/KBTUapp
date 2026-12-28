import type { Page } from '@playwright/test';
import type { Qa } from './fixtures';

export const SMP = 'KBTU SMP', SECOND = 'Campus workshop';
export const EVENT_AT = Date.parse('2027-01-01T18:30:00+05:00') / 1000;
export const cases = [
  { name: 'single', now: Date.parse('2026-12-28T10:00:00+05:00') / 1000, two: false, near: false },
  { name: 'two', now: Date.parse('2026-12-28T10:00:00+05:00') / 1000, two: true, near: false },
  { name: 'tomorrow', now: Date.parse('2026-12-31T00:01:00+05:00') / 1000, two: false, near: true },
  { name: 'today', now: Date.parse('2027-01-01T10:00:00+05:00') / 1000, two: false, near: true },
] as const;

/** Only qa.py's made-up people and events. The same fixture is used for regressions and review pictures. */
export async function seedOnce(qa: Qa, page: Page, scenario: typeof cases[number]) {
  qa.sql(`DELETE FROM registrations WHERE event_id != 2;
    DELETE FROM events WHERE id NOT IN (${scenario.two ? '1, 2' : '2'});
    DELETE FROM posts;
    DELETE FROM schedule_classes;
    UPDATE events SET title = '${SMP}', starts_at = ${EVENT_AT}, ends_at = ${EVENT_AT + 3 * 3600} WHERE id = 2;
    UPDATE events SET title = '${SECOND}', starts_at = ${EVENT_AT + 86400}, ends_at = ${EVENT_AT + 86400 + 3 * 3600}, price = NULL WHERE id = 1;`);
  await page.addInitScript((now) => {
    // Yesterday's untapped pick reproduces the owner's ticket + Soon + Events screen on the base revision.
    localStorage.setItem('kbtu.hero', JSON.stringify({ s: {}, t: {}, d: Math.floor((now + 5 * 3600) / 86400) - 1,
      k: 'e2', hit: false, pd: 0, pk: '', phit: false, seen: [], tk: [] }));
  }, scenario.now);
}
