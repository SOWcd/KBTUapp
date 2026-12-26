// The semester recap for the two specs that look at it (recap-snap, recap-film-snap): the switch on, the server's facts
// and the saved week stood in for (made-up numbers in the real shape), the clock moved past the term's end.
import { expect, settled, type OpenOpts, type Phone, type Qa, type Who } from './fixtures';
import type { Page } from '@playwright/test';

const campus = { students: 3104, friendships: 9100, events: 58, checkins: 940, memberships: 2300, posts: 610 };
const c = (weekday: number, begins: string, ends: string, subject: string, room: string) => ({ weekday, begins, ends, subject, kind: null, room, teacher: null });
export const STUDENTS = {
  rich: {
    mine: { no: 412, clubs: 2, events: 7, friends: 19, days: 22, chess: 5, chessWins: 3, posts: 4 },
    week: [c(1, '08:00', '09:50', 'Algorithms', '388'), c(1, '10:00', '10:50', 'Physics', '162'), c(1, '11:00', '12:50', 'Calculus', '388'),
      c(2, '09:00', '10:50', 'Databases', '388'), c(2, '11:00', '11:50', 'English', '403'), c(3, '10:00', '11:50', 'Physics', '162'),
      c(4, '08:00', '08:50', 'Algorithms', '388'), c(4, '09:00', '10:50', 'Calculus', '388'), c(4, '11:00', '12:50', 'Databases', '256'),
      c(4, '14:00', '14:50', 'History', '403'), c(5, '12:00', '13:50', 'English', '403')],
  },
  empty: { mine: { no: 3051, days: 1 }, week: [] },
  none: { mine: {}, week: [] }, // nothing of their own in an app with no crowd yet
  guest: { mine: {}, week: [] }, // signed in with Telegram alone: the campus's facts, then the invitation
};
export type Kind = keyof typeof STUDENTS;
export const OUT = 'e2e/results/ux/recap';

export async function openRecap(page: Page, qa: Qa, open: (who: Who, opts?: OpenOpts) => Promise<Phone>, kind: Kind, lang = 'ru'): Promise<Phone> {
  qa.sql("INSERT OR REPLACE INTO meta (key, value) VALUES ('recap', 'on')");
  await page.addInitScript((lang) => { try { localStorage.setItem('kb-lang', lang); } catch { /* storage blocked */ } }, lang);
  await page.route('**/api/recap', (r) => r.fulfill({ json: { mine: STUDENTS[kind].mine, campus: kind === 'none' ? {} : campus } }));
  await page.route('**/api/me/schedule', (r) => r.fulfill({ json: STUDENTS[kind].week }));
  const p = await settled(await open('Ali'));
  await page.clock.setSystemTime(new Date('2026-12-26T06:00:00Z')); // the autumn term is over: its classes are counted
  return p;
}
export async function enter(page: Page): Promise<void> {
  await page.locator('.rdoor').click();
  await expect(page.locator('.recap .next')).toBeVisible(); // the facts are in
  await page.waitForTimeout(700); // the pane in place
}
