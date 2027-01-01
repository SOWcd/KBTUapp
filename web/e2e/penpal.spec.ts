import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const AT = 1797525000; // Dec 17, 21:30 Almaty
test.use({ qaArgs: ['--penpal', '--now', String(AT)] });

test('pen pal receives each message while the chat stays open', async ({ open, page, qa }) => {
  // Ali and Bota have already been matched. Keep only the recipient's browser open so it stays visible.
  qa.sql(`INSERT INTO penpal_people (user_id, consent, consent_at, joins) VALUES (2, 'pp1', ${AT}, 1), (3, 'pp1', ${AT}, 1);
    INSERT INTO penpal_pairs (a, b, a_mask, b_mask, created_at) VALUES (2, 3, 0, 7, ${AT});`);
  const init = new URLSearchParams(qa.link('Bota').split('#')[1]).get('tgWebAppData')!;
  const partnerPost = (path: string, data?: { text: string }) => page.request.post(`${qa.url}/api/penpal/${path}`, {
    headers: { Authorization: `tma ${init}` }, data,
  });
  await open('Ali');
  await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['tab.profile'], exact: true }).click();
  const idle = page.waitForResponse((r) => {
    const u = new URL(r.url());
    return u.pathname === '/api/penpal' && u.searchParams.has('v') && r.status() === 204;
  });
  await page.getByRole('button', { name: ru['cap.penpal'], exact: true }).click();
  expect((await idle).headers()['cache-control']).toBe('private, no-store');
  const sheet = page.getByRole('dialog').last();
  const messages = sheet.getByRole('log');

  async function receive(text: string) {
    expect((await partnerPost('msgs', { text })).ok()).toBe(true);
    await expect(messages.getByText(text, { exact: true })).toBeVisible({ timeout: 2000 });
  }
  await receive('First incoming message');

  const written = Promise.withResolvers<boolean>();
  const release = Promise.withResolvers<void>();
  await page.route('**/api/penpal/msgs', async (route) => {
    const response = await route.fetch();
    written.resolve(response.ok());
    await release.promise;
    await route.fulfill({ response });
  });
  const own = 'An outgoing message';
  const composer = sheet.getByPlaceholder(ru['pp.ph']);
  await composer.fill(own);
  try {
    await composer.press('Enter');
    expect(await written.promise).toBe(true);
    await receive('Second incoming message');
    await expect(messages.getByText(own, { exact: true })).toHaveCount(1);
  } finally {
    release.resolve();
  }

  expect((await partnerPost('leave')).ok()).toBe(true);
  await expect(sheet.getByText(ru['pp.left'], { exact: true })).toBeVisible();
  await expect(messages).toHaveCount(0);
});
