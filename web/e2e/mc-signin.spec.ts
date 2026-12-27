// The provider is stood in for at the claim boundary; sign-up and SMP writes use the seeded server.
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const NOW = 1797318000;
test.use({ qaArgs: ['--mc', '--now', String(NOW)] });

for (const returnBy of ['activation', 'new launch'] as const) {
  test(`SMP guest signs in and applies after ${returnBy}`, async ({ page, open, qa }) => {
    qa.sql('DELETE FROM students WHERE user_id = 2;');
    const counts = { 'mc.signin.show': 0, 'mc.signin.tap': 0 };
    await page.route('**/api/stats', (route) => {
      const sent = route.request().postDataJSON();
      for (const key of ['mc.signin.show', 'mc.signin.tap'] as const) counts[key] += sent[key] ?? 0;
      return route.continue();
    });
    await page.clock.setFixedTime(new Date(NOW * 1000));
    const phone = await open('Ali', { path: '/?startapp=mc' });
    await page.bringToFront();
    const enter = page.getByRole('button', { name: ru['mc.signIn'], exact: true });
    await expect(enter).toBeVisible();
    await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toHaveCount(0);
    await phone.look('SMP before KBTU sign-in');
    await enter.click();
    const microsoft = page.getByRole('button', { name: ru['login.ms'], exact: true });
    await expect(microsoft).toBeVisible();
    await page.evaluate(() => dispatchEvent(new Event('pagehide')));
    await expect.poll(() => counts).toEqual({ 'mc.signin.show': 1, 'mc.signin.tap': 1 });
    await phone.look('Existing KBTU sign-in');
    await microsoft.click();
    await expect.poll(() => page.evaluate(() => {
      const events = (window as unknown as { __tg: { events: [string, { url?: string }][] } }).__tg.events;
      return events.some(([type, data]) => type === 'web_app_open_link' && new URL(data.url!).pathname === '/ms/go');
    })).toBe(true);

    // Only made-up QA data: the Microsoft result is not a real credential or provider interaction.
    await page.route('**/api/ms/claim', (route) => {
      qa.sql(`INSERT OR REPLACE INTO meta (key, value) VALUES ('ms:2', json_object(
        'oid', 'smp-test-ali', 'email', 'smp-test-ali@kbtu.kz', 'first', 'Ali', 'last', 'Testov',
        'profile', json('{}'), 'at', ${NOW}));`);
      return route.fulfill({ json: { ok: true } });
    });
    if (returnBy === 'new launch') await page.goto(qa.link('Ali', { path: `/?startapp=ms_${'q'.repeat(24)}` }));
    else await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    await page.bringToFront();
    await expect(page.getByLabel(ru['login.sid'], { exact: true })).toBeVisible();
    await phone.look('KBTU student ID after Microsoft');
    await page.getByLabel(ru['login.sid'], { exact: true }).fill('24B039876');
    await page.getByRole('button', { name: ru['login.submit'], exact: true }).click();
    await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toBeVisible();
    await expect(enter).toHaveCount(0);
    await phone.look('Returned to SMP form');
    await page.getByLabel(ru['mc.nick'], { exact: true }).fill('New_Miner');
    await page.getByLabel(ru['mc.discord'], { exact: true }).fill('test.miner');
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    await page.getByRole('button', { name: ru['mc.rules'], exact: true }).click();
    // Telegram records the external rules link; the test does not fetch the organizer's document.
    await expect.poll(() => page.evaluate(() => {
      const events = (window as unknown as { __tg: { events: [string, { url?: string }][] } }).__tg.events;
      return events.some(([type, data]) => type === 'web_app_open_link' && data.url?.startsWith('https://docs.google.com/'));
    })).toBe(true);
    await page.getByRole('checkbox', { name: ru['mc.readRules'] }).check();
    await page.getByRole('checkbox', { name: ru['mc.consent'] }).check();
    await page.getByRole('button', { name: ru['mc.apply'], exact: true }).click();
    await expect(page.getByLabel(ru['mc.code'], { exact: true })).toBeVisible();
    await phone.look('SMP application sent');
    const state = await phone.api<{ mine: { nickname: string } }>('/api/mc');
    expect(state.mine.nickname).toBe('New_Miner');
  });
}

test('an unconfirmed student can sign in; a confirmed ineligible student sees the notice', async ({ page, open, qa }) => {
  qa.sql('UPDATE students SET manual = 1, ms_oid = NULL WHERE user_id = 2;');
  const phone = await open('Ali', { path: '/?startapp=mc' });
  await page.bringToFront();
  await page.getByRole('button', { name: ru['mc.signIn'], exact: true }).click();
  await expect(page.getByRole('button', { name: ru['login.ms'], exact: true })).toBeVisible();
  // A completed Microsoft return with an account still excluded by the server (deletion pending).
  qa.sql(`UPDATE students SET manual = 0, ms_oid = 'smp-test-ali' WHERE user_id = 2;
    UPDATE users SET delete_at = ${NOW + 86400} WHERE id = 2;`);
  await page.goto('about:blank'); // the same address with another hash would not load the app again
  await page.goto(qa.link('Ali', { path: '/?startapp=mc' }));
  await expect(page.getByText(ru['mc.student'], { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: ru['mc.signIn'], exact: true })).toHaveCount(0);
  await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toHaveCount(0);
  await phone.look('Confirmed but not eligible for SMP');
});
