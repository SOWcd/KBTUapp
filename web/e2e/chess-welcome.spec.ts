import { test, expect, reload } from './fixtures';

test('Chess is announced once and opens the lobby', async ({ open }) => {
  const { page } = await open('Dana', { chessWelcome: true });
  const notice = page.getByRole('region', { name: '\u0412 KBTU App \u043f\u043e\u044f\u0432\u0438\u043b\u0438\u0441\u044c \u0448\u0430\u0445\u043c\u0430\u0442\u044b' });
  await expect(notice).toBeVisible();
  await notice.getByRole('button', { name: '\u041e\u0442\u043a\u0440\u044b\u0442\u044c \u0448\u0430\u0445\u043c\u0430\u0442\u044b' }).click();
  await expect(page.getByRole('button', { name: '\u041d\u0430\u0439\u0442\u0438 \u0441\u043e\u043f\u0435\u0440\u043d\u0438\u043a\u0430' })).toBeVisible();

  await page.clock.install();
  await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/chess/challenges') && r.ok()),
    reload(page),
  ]);
  await page.clock.runFor(2000);
  await expect(notice).toHaveCount(0);
});

test('The Telegram chess link opens the friends inbox', async ({ open }) => {
  const { page } = await open('Dana', { path: '/?startapp=chess_invites', chessWelcome: true });
  await expect(page.getByRole('heading', { name: '\u0422\u0432\u043e\u0438 \u0434\u0440\u0443\u0437\u044c\u044f' })).toBeVisible();
});
