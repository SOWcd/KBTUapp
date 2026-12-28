// The Gallery as pictures for a person to look at, at 375 px (the viewer also at 320) in both themes (the snap-* projects; e2e/results/gallery,
// the snapshots workflow's artifact `gallery`): its page (top and end), a place's album, an event's album, the photo
// viewer. Nothing is compared; the layout checks (fixtures.ts `look`) run on each.
import { mkdirSync } from 'node:fs';
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/gallery';
const photo = new RegExp(`^${ru['fc.photo']} \\d+$`);

// `pills`: Telegram Desktop's launch, where the top corners are ours: the side pills flank the capsule
for (const pills of [false, true]) test(`the Gallery: its page, an album, the viewer${pills ? ', with the side pills' : ''}`, async ({ page, open }, info) => {
  const p = await settled(await open('Ali', { version: '8.0', ...(pills ? { platform: 'tdesktop' } : {}) }));
  const shot = async (name: string) => {
    await page.waitForTimeout(1200); // the pictures in
    await page.clock.fastForward(5000); // the capsule at rest
    mkdirSync(OUT, { recursive: true });
    await page.screenshot({ path: `${OUT}/${name}${pills ? '-pills' : ''}-${info.project.metadata.theme}.png`, animations: 'disabled' });
    await p.look(name);
  };
  if (pills) {
    await page.locator('header').getByRole('button', { name: ru['web.menu'], exact: true }).click(); // the right pill's shelf
    await page.getByRole('menuitem', { name: ru['gallery.title'], exact: true }).click();
  } else await page.getByRole('button', { name: ru['gallery.title'], exact: true }).first().click();
  const home = page.getByRole('region', { name: ru['gallery.title'], exact: true });
  await expect(home.getByRole('button', { name: photo }).first()).toBeVisible();
  await shot('1-home');
  if (!pills) {
    await home.evaluate((el) => el.scrollTo(0, el.scrollHeight));
    await shot('2-home-end');
    await home.evaluate((el) => el.scrollTo(0, 0));
    // a place's album, then back to the page
    await home.locator('.places button').first().click();
    const main = page.getByRole('region', { name: ru['gallery.place.main'], exact: true });
    await expect(main.getByRole('button', { name: photo }).first()).toBeVisible();
    await shot('3-place');
    await p.back.press();
    await expect(main).toHaveCount(0);
  }
  // an event's album, and a photo of it
  await home.locator('.shelf button').first().click();
  const album = page.getByRole('region', { name: 'Karaoke night', exact: true });
  await expect(album.getByRole('button', { name: photo }).first()).toBeVisible();
  await shot('4-album');
  await album.getByRole('button', { name: photo }).nth(2).click();
  await expect(page.locator('.viewer .film')).toBeVisible();
  await shot('5-viewer');
  for (const width of [375, 320]) {
    await page.setViewportSize({ width, height: 812 });
    if (pills) await page.locator('header').getByRole('button', { name: ru['common.more'], exact: true }).click();
    const save = page.getByRole(pills ? 'menuitem' : 'button', { name: ru['common.save'], exact: true });
    await expect(save).toBeEnabled();
    await shot(`6-save-${width}`);
    await save.click();
    await expect.poll(() => page.evaluate(() => {
      const events = (window as unknown as { __tg: { events: [string, unknown][] } }).__tg.events;
      return events.filter(([type]) => type === 'web_app_request_file_download').length;
    })).toBe(width === 375 ? 1 : 2);
    const request = await page.evaluate(() => {
      const events = (window as unknown as { __tg: { events: [string, { url?: string; file_name?: string }][] } }).__tg.events;
      return events.filter(([type]) => type === 'web_app_request_file_download').at(-1)![1];
    });
    expect(request.file_name).toBe('kbtu-photo.jpg');
    expect(request.url).toMatch(/^https:\/\/[^/]+\/media\/[a-f0-9]{2}\/[a-f0-9]{64}\.jpg\?download=1$/);
    await page.evaluate(() => {
      (window as unknown as { Telegram: { WebView: { receiveEvent: (type: string, data: unknown) => void } } }).Telegram.WebView.receiveEvent('file_download_requested', { status: 'cancelled' });
    });
  }
});
