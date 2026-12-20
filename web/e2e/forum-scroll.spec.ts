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
  // A nested event's questions open near its bottom; verify upward first there without moving it by script.
  const direction = room.below > 180 ? 1 : -1;
  expect(direction === 1 ? room.below : before, `room to scroll (${JSON.stringify(room)})`).toBeGreaterThan(180);
  const { width, height } = page.viewportSize()!;
  const x = Math.round(width / 2), y = Math.round(height * 0.6);
  if (cdp) await drag(page, cdp, x, y, -160 * direction);
  else { await page.mouse.move(x, y); await page.mouse.wheel(0, 160 * direction); }
  await expect.poll(async () => ((await top()) - before) * direction, { message: 'the uncovered screen scrolls after dismissal' }).toBeGreaterThan(40);
  const moved = await top();
  if (cdp) await drag(page, cdp, x, y - 160 * direction, 160 * direction);
  else await page.mouse.wheel(0, -160 * direction);
  await expect.poll(async () => (moved - (await top())) * direction, { message: 'the uncovered screen scrolls back' }).toBeGreaterThan(40);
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

// CommentsSheet shares Sheet with the forum, but closes onto another sheet instead of a tab.
// Club stories have no comment control; their event rows lead to the same event/questions path.
test.describe('nested discussions at 390 by 844', () => {
  test.use({ viewport: { width: 390, height: 844 } });
  for (const source of ['Today news', 'Today event', 'club event'] as const) {
    for (const dismiss of ['Back', 'scrim', 'swipe'] as const) {
      test(`${source} scrolls after closing nested comments by ${dismiss}`, async ({ page, open, qa, browserName }) => {
        test.skip(browserName !== 'chromium' && dismiss === 'swipe', 'Native touch injection requires Chromium CDP');
        qa.sql(`INSERT INTO posts (org_id, author_id, title, body, created_at)
          WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 12)
          SELECT 1, 1, 'Scroll check news ' || i, 'Campus news with enough words to wrap over several lines on a phone.',
            CAST(strftime('%s', 'now') AS INTEGER) - i * 3600 FROM n;
          UPDATE events SET description = replace(hex(zeroblob(30)), '00', 'Bring a board game and meet the club. ' || char(10))
            WHERE id = 2;`);
        const ali = await open('Ali');
        await page.bringToFront();
        expect(await page.evaluate(() => document.hidden)).toBe(false);
        let parent: Locator;
        let opener: Locator;
        if (source === 'Today news') {
          await page.locator('.mapb').click({ button: 'right' });
          await page.getByRole('menuitem', { name: tr('page.news'), exact: true }).click();
          parent = page.getByRole('dialog', { name: tr('page.news'), exact: true });
          opener = parent.locator('article', { hasText: 'Scroll check news 1' }).first()
            .getByRole('button', { name: tr('cm.title'), exact: true });
        } else {
          if (source === 'club event') {
            await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
            await page.getByRole('button', { name: /^Open Mic Club\b/ }).first().click();
            const club = page.getByRole('dialog', { name: tr('cap.club'), exact: true });
            await club.getByText('Board games night', { exact: true }).first().click();
          } else await page.getByRole('button', { name: 'Board games night', exact: true }).first().click();
          parent = page.getByRole('dialog', { name: tr('cap.event'), exact: true });
          opener = parent.getByRole('button', { name: tr('cm.titleEvent'), exact: true });
        }
        const body = parent.locator(':scope > .body.scroll');
        const thread = page.getByRole('dialog', { name: tr(source === 'Today news' ? 'cm.title' : 'cm.titleEvent'), exact: true });
        const cdp = browserName === 'chromium' ? await page.context().newCDPSession(page) : undefined;
        try {
          // Reopen the same thread to catch stale drag listeners and incorrect nested chrome ownership.
          for (let repeat = 0; repeat < 2; repeat++) {
            await opener.click();
            const position = await body.evaluate((el) => el.scrollTop);
            await expect(thread.getByText(tr(source === 'Today news' ? 'cm.empty' : 'cm.emptyEvent'), { exact: true })).toBeVisible();
            await expect.poll(() => thread.evaluate((el) => el.getAnimations().every((a) => a.playState !== 'running'))).toBe(true);
            await page.waitForTimeout(360); // the shared scrim rejects the second tap of a double tap for 350 ms
            if (dismiss === 'Back') await ali.back.press();
            else if (dismiss === 'scrim') {
              const box = (await thread.boundingBox())!;
              await page.locator('.scrim').last().click({ position: { x: 12, y: box.y / 2 } });
            } else {
              const grip = (await thread.locator('.grip').boundingBox())!;
              await drag(page, cdp!, grip.x + grip.width / 2, grip.y + grip.height / 2, 180);
            }
            await expect(thread).toHaveCount(0);
            await expect(parent).toBeVisible();
            await expect(page.locator('html')).toHaveAttribute('data-sheet');
            await expect.poll(() => ali.back.shown()).toBe(true);
            expect(await body.evaluate((el) => el.scrollTop), 'closing comments keeps the underlying scroll position').toBeCloseTo(position, 0);
            await scrollsBothWays(page, body, cdp);
          }
        } finally {
          await cdp?.detach();
        }
      });
    }
  }
});

// CSS assertions catch a rim hidden by state or stacking changes. Screenshots taken with the finger still down
// provide compositor evidence too; they need visual review, since computed style cannot detect a dropped GPU layer.
test.describe('bar rims at 390 by 844', () => {
  test.use({ viewport: { width: 390, height: 844 } });
  for (const theme of ['dark', 'light'] as const) {
    test(`bar rims keep their paint while scrolling in ${theme}`, async ({ page, qa, open, browserName }, info) => {
      qa.sql(`WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 12)
        INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at, posted_at, sign)
        SELECT 3, 'Campus scroll check, with a few lines of text to move behind the floating bars. #' || i, 0, 'live', 100 - i,
          (SELECT created_at FROM fchan_posts WHERE id = 1) - i * 3600,
          (SELECT posted_at FROM fchan_posts WHERE id = 1) - i * 3600, 'Bota' FROM n;`);
      await open('Ali');
      await page.bringToFront();
      expect(await page.evaluate(() => document.hidden)).toBe(false);
      await page.evaluate((dark) => {
        (window as unknown as { Telegram: { WebView: { receiveEvent: (e: string, data: unknown) => void } } })
          .Telegram.WebView.receiveEvent('theme_changed', { theme_params: { bg_color: dark ? '#000000' : '#ffffff', text_color: dark ? '#ffffff' : '#000000' } });
      }, theme === 'dark');
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      await expect(page.locator('html')).not.toHaveClass(/vt-solid/);
      await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.forum') }).click();
      const feed = page.locator('.tab.on .page.scroll');
      const bars = page.locator('.cap.glass, nav.nav.glass');
      await expect(bars).toHaveCount(2);
      for (const bar of await bars.all()) await expect(bar).toBeVisible();
      await expect.poll(() => bars.evaluateAll((nodes) => nodes.every((el) =>
        el.getAnimations().every((a) => a.playState !== 'running') && Number(getComputedStyle(el).opacity) === 1))).toBe(true);
      const paint = () => bars.evaluateAll((nodes) => nodes.map((el) => {
        const rim = getComputedStyle(el, '::after'), host = getComputedStyle(el), box = el.getBoundingClientRect();
        return { content: rim.content, opacity: rim.opacity, display: rim.display, visibility: rim.visibility,
          background: rim.backgroundImage, color: rim.backgroundColor, mask: rim.maskImage,
          composite: rim.maskComposite, padding: rim.paddingTop, z: rim.zIndex,
          hostOpacity: host.opacity, hostVisibility: host.visibility,
          x: box.x, y: box.y, width: box.width, height: box.height };
      }));
      const before = await paint();
      for (const rim of before) {
        expect(rim.content).not.toBe('none');
        expect(rim.opacity).toBe('1');
        expect(rim.display).not.toBe('none');
        expect(rim.visibility).toBe('visible');
        expect(rim.background).not.toBe('none');
        expect(rim.mask).not.toBe('none');
        expect(parseFloat(rim.padding)).toBeGreaterThan(0);
      }
      await info.attach(`bars-${theme}-rest`, { body: await page.screenshot({ animations: 'allow' }), contentType: 'image/png' });
      const cdp = browserName === 'chromium' ? await page.context().newCDPSession(page) : undefined;
      try {
        const start = await feed.evaluate((el) => el.scrollTop);
        if (cdp) await touch(cdp, 'touchStart', 195, 650);
        else await page.mouse.move(195, 600);
        for (let step = 1; step <= 8; step++) {
          if (cdp) await touch(cdp, 'touchMove', 195, 650 - step * 45);
          else await page.mouse.wheel(0, 45);
          await page.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => resolve())));
          expect(await paint(), `both rims at scroll step ${step}`).toEqual(before);
          if (step === 4 || step === 8) {
            await info.attach(`bars-${theme}-scroll-${step}`, { body: await page.screenshot({ animations: 'allow' }), contentType: 'image/png' });
          }
        }
        await expect.poll(() => feed.evaluate((el) => el.scrollTop), { message: 'content moved beneath both bars' }).toBeGreaterThan(start + 100);
      } finally {
        if (cdp) { await touch(cdp, 'touchEnd'); await cdp.detach(); }
      }
    });
  }
});
