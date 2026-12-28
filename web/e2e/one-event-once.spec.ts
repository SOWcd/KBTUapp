// The first screen of the Afisha says an event once: the only one coming, my ticket to it held, stood in my ticket's row,
// in "Soon" and in "Events" at the same time (owner, Dec 28).
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const TITLE = 'KBTU SMP', AT = Date.parse('2027-01-01T18:30:00+05:00') / 1000;

for (const [name, day, near] of [['four days before', '2026-12-28', false], ['the day before', '2026-12-31', true], ['the day', '2027-01-01', true]] as const) {
  const now = Date.parse(`${day}T10:00:00+05:00`) / 1000;
  test.describe(`one event, ${name}`, () => {
    test.use({ qaArgs: ['--now', String(now)] });
    test(near ? 'its ticket is one tap away, no "Soon"' : 'stands in "Events" alone', async ({ open, page, qa }) => {
      await page.clock.install({ time: now * 1000 });
      qa.sql(`DELETE FROM registrations WHERE event_id != 2; DELETE FROM events WHERE id != 2; DELETE FROM posts;
        UPDATE events SET title = '${TITLE}', starts_at = ${AT}, ends_at = ${AT + 3 * 3600} WHERE id = 2;`);
      // yesterday's card, not tapped, steps aside today (lib/hero.ts stale): four days before, nothing leads; a near ticket leads anyway
      await page.addInitScript((d) => localStorage.setItem('kbtu.hero', JSON.stringify({ s: {}, t: {}, d, k: 'e2', hit: false, pd: 0, pk: '', phit: false, seen: [], tk: [] })),
        Math.floor((now + 5 * 3600) / 86400) - 1);
      const ali = await open('Ali', { platform: 'ios' });
      // a new award may open over the launch: put aside, as the person would
      await page.addLocatorHandler(page.getByText(ru['unlock.kicker'], { exact: true }).first(), () => ali.back.press());
      const home = page.locator('.tab.home .page');
      await expect(home.locator('.agenda').getByText(TITLE, { exact: true })).toHaveCount(1);
      await expect(home.locator('.t26')).toBeAttached();
      await expect(home.locator('.t26').getByText(TITLE, { exact: true })).toHaveCount(near ? 1 : 0);
      await expect(home.getByRole('heading', { name: ru['studio.upcoming'], exact: true })).toHaveCount(0);
      if (!near) return;
      await home.locator('.t26').getByRole('button', { name: ru['event.ticket'], exact: true }).click();
      await expect(page.getByRole('group', { name: ru['event.ticket'] })).toBeVisible();
    });
  });
}
