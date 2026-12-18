// Regression: dismissing a post's comments must give the feed its scroll back, including Back during a pull.
// Chromium uses real browser touch input; WebKit covers button dismissal with wheel input (CDP is Chromium-only).
import { test, expect } from './fixtures';
import type { CDPSession, Locator, Page } from '@playwright/test';
import ru from '../src/lib/i18n/ru';

const tr = (k: keyof typeof ru) => ru[k] as string;

async function touch(cdp: CDPSession, type: 'touchStart' | 'touchMove' | 'touchEnd', x = 0, y = 0) {
  await cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y, id: 1 }] });
}

async function drag(page: Page, cdp: CDPSession, x: number, y: number, dy: number, end = true) {
  await touch(cdp, 'touchStart', x, y);
  for (let i = 1; i <= 10; i++) {
    await page.waitForTimeout(16); // a finger's movement over successive frames
    await touch(cdp, 'touchMove', x, y + dy * i / 10);
  }
  if (end) {
    await page.waitForTimeout(100); // stop the finger before lifting: no momentum between the direction assertions
    await touch(cdp, 'touchEnd');
  }
}

async function scrollsBothWays(page: Page, feed: Locator, cdp?: CDPSession) {
  const top = () => feed.evaluate((el) => el.scrollTop);
  const before = await top();
  const room = await feed.evaluate((el) => ({ below: el.scrollHeight - el.clientHeight - el.scrollTop, height: el.scrollHeight, view: el.clientHeight }));
  expect(room.below, `room to scroll down (${JSON.stringify(room)})`).toBeGreaterThan(180);
  const { width, height } = page.viewportSize()!;
  const x = Math.round(width / 2), y = Math.round(height * 0.6);
  if (cdp) await drag(page, cdp, x, y, -160);
  else { await page.mouse.move(x, y); await page.mouse.wheel(0, 160); }
  await expect.poll(top, { message: 'the feed scrolls down after dismissal' }).toBeGreaterThan(before + 40);
  const down = await top();
  if (cdp) await drag(page, cdp, x, y - 160, 160);
  else await page.mouse.wheel(0, -160);
  await expect.poll(top, { message: 'the feed scrolls up after dismissal' }).toBeLessThan(down - 40);
}

for (const dismiss of ['Back button', 'scrim', 'swipe', 'Back during pull'] as const) {
  test(`the forum scrolls after closing comments by ${dismiss}`, async ({ page, open, qa, browserName }) => {
    test.skip(browserName !== 'chromium' && (dismiss === 'swipe' || dismiss === 'Back during pull'), 'Native touch injection requires Chromium CDP');
    // qa.py's hackathon post is the oldest of three, the feed's last: older posts under it give the feed room both ways
    qa.sql(`WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 8)
      INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at, posted_at, sign)
      SELECT 3, 'An older post about the campus, long enough to wrap over a few lines of the feed. #' || i, 0, 'live', 100 - i,
        (SELECT created_at FROM fchan_posts WHERE id = 1) - i * 3600, (SELECT posted_at FROM fchan_posts WHERE id = 1) - i * 3600, 'Bota'
      FROM n;`);
    const ali = await open('Ali');
    await page.bringToFront();
    expect(await page.evaluate(() => document.hidden)).toBe(false);
    await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.forum') }).click();
    const post = page.locator('article', { hasText: 'Who wants to team up for the hackathon' });
    await expect(post).toBeVisible();
    const feed = page.locator('.tab.on .page.scroll');
    const thread = page.getByRole('dialog', { name: tr('fct.title'), exact: true });
    const cdp = browserName === 'chromium' ? await page.context().newCDPSession(page) : undefined;

    try {
      // Reopening through the other entry point also catches state left by the previous dismissal.
      for (const entry of ['comments button', 'post text']) {
        const opener = entry === 'post text' ? post.locator('.tx')
          : post.getByRole('button', { name: new RegExp(`^${tr('fc.discuss')} \\d+`) });
        await opener.click();
        await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
        await expect.poll(() => ali.back.shown()).toBe(true);
        // Wait for the entrance, including the scrim's double-tap guard, without freezing animations.
        await expect.poll(() => thread.evaluate((el) => el.getAnimations().every((a) => a.playState !== 'running'))).toBe(true);

        if (dismiss === 'Back button') await ali.back.press();
        else if (dismiss === 'scrim') {
          const box = (await thread.boundingBox())!;
          await page.locator('.scrim').click({ position: { x: 12, y: box.y / 2 } });
        } else {
          const grip = (await thread.locator('.grip').boundingBox())!;
          await drag(page, cdp!, grip.x + grip.width / 2, grip.y + grip.height / 2,
            dismiss === 'swipe' ? 180 : 40, dismiss === 'swipe');
          if (dismiss === 'Back during pull') {
            await page.evaluate(() => {
              window.addEventListener('touchmove', (e) => {
                document.documentElement.dataset.testMovePrevented = String(e.defaultPrevented);
              }, { once: true, passive: true });
            });
            await ali.back.press();
            // The finger is still down when Telegram's Back arrives: no subsequent move may be cancelled by the exit.
            await touch(cdp!, 'touchMove', grip.x + grip.width / 2, grip.y + grip.height / 2 + 60);
            await expect(page.locator('html')).toHaveAttribute('data-test-move-prevented', 'false');
            await touch(cdp!, 'touchEnd');
            await page.evaluate(() => { delete document.documentElement.dataset.testMovePrevented; });
          }
        }

        await expect(thread).toHaveCount(0);
        await expect(page.locator('.scrim')).toHaveCount(0);
        await expect(page.locator('html')).not.toHaveAttribute('data-sheet');
        await expect.poll(() => ali.back.shown()).toBe(false);
        await scrollsBothWays(page, feed, cdp);
      }
    } finally {
      await cdp?.detach();
    }
  });
}
