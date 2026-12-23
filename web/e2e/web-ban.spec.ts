import { test, expect } from './fixtures';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'en'));
});

for (const details of [
  { reason: 'Platform access suspended', contact: 'app_help' },
  { reason: '', contact: '' },
  { reason: null, contact: null },
]) {
  test(`a browser platform ban shows its details instead of offline: ${JSON.stringify(details)}`, async ({ page, qa }) => {
    await page.route(/\/api\/me(?:\?|$)/, (route) => route.fulfill({
      status: 403, json: { error: 'forbidden', message: 'banned', ...details },
    }));
    await page.goto(qa.url);

    const ban = page.getByRole('alertdialog', { name: 'Access blocked' });
    await expect(ban).toBeVisible();
    await expect(ban.getByText('To delete your data, write to the creator.')).toBeVisible();
    if (details.reason) await expect(ban.getByText(`Reason: ${details.reason}`)).toBeVisible();
    else await expect(ban.getByText(/^Reason:/)).toHaveCount(0);
    const appeal = ban.getByRole('button', { name: 'Write if this is a mistake' });
    if (details.contact) await expect(appeal).toBeVisible();
    else await expect(appeal).toHaveCount(0);
    await expect(page.getByText('No connection. Check your internet')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Try again' })).toHaveCount(0);
    await expect(page.locator('#boot')).toHaveCount(0);
    if (details.contact) {
      await page.route('https://t.me/**', (route) => route.fulfill({ contentType: 'text/html', body: '' }));
      await appeal.click();
      await expect(page).toHaveURL(`https://t.me/${details.contact}`);
    }
  });
}

for (const failure of ['network', 'server', 'unauthorized'] as const) {
  test(`browser entry distinguishes ${failure} from a platform ban`, async ({ page, qa }) => {
    await page.route(/\/api\/me(?:\?|$)/, (route) => failure === 'network' ? route.abort('failed') : route.fulfill({
      status: failure === 'unauthorized' ? 401 : 500,
      json: failure === 'unauthorized' ? { error: 'unauthorized', message: 'web_session' } : { error: 'unavailable' },
    }));
    await page.goto(qa.url);

    const message = failure === 'network' ? 'No connection. Check your internet' : failure === 'server' ? "The server isn't answering. Try again in a minute" : 'Come on in';
    await expect(page.getByText(message, { exact: true })).toBeVisible();
    await expect(page.getByRole('alertdialog')).toHaveCount(0);
    if (failure !== 'network') await expect(page.getByText('No connection. Check your internet')).toHaveCount(0);
    if (failure !== 'unauthorized') await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible();
  });
}
