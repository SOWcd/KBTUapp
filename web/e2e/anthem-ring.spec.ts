// The anthem's ring (screens/sheets/anthemRing.ts): it draws while the song plays in sight and at no other time, and gives
// the graphics back as the sheet goes. The song is a stand-in: the test browser has no AAC.
import { test, expect, settled, mapItem } from './fixtures';
import { song } from './anthem';
import ru from '../src/lib/i18n/ru';

test('the anthem: the ring draws only while the song plays in sight, and is freed', async ({ page, open }) => {
  await song(page);
  const p = await settled(await open('Ali'));
  const draws = async (ms = 600) => { const n = () => page.evaluate(() => (window as unknown as { __draws: number }).__draws), was = await n(); await page.waitForTimeout(ms); return (await n()) - was; };
  await (await mapItem(page, ru['anthem.title'] as string)).click();
  const sheet = page.getByRole('dialog', { name: ru['anthem.title'] as string }), play = sheet.locator('.play');
  await expect(play).toBeVisible();
  await expect.poll(() => page.evaluate(() => (window as unknown as { __draws: number }).__draws)).toBeGreaterThan(0); // its first, still frame
  await page.waitForTimeout(500);
  expect(await draws(), 'before the first play').toBe(0);
  await play.click();
  await page.waitForTimeout(500);
  expect(await draws(), 'playing').toBeGreaterThan(2);
  await sheet.locator('.ln').nth(1).click();
  await expect(sheet.locator('.ln.now')).toHaveAttribute('data-i', '1');
  await play.click();
  await page.waitForTimeout(300);
  expect(await draws(), 'paused').toBe(0);
  await play.click();
  await sheet.locator('.rnd').nth(1).click(); // to the background: the song goes on, the ring does not
  await expect(sheet).toHaveCount(0);
  expect(await draws(), 'in the background').toBe(0);
  expect(await page.evaluate(() => (window as unknown as { __gl: WebGLRenderingContext }).__gl.isContextLost()), 'the context is given back').toBe(true);
  await p.look('anthem in the background');
});

test.describe('reduced motion', () => {
  test.use({ reducedMotion: 'reduce' });
  test('the anthem: the ring is an engraving', async ({ page, open }) => {
    await song(page);
    await settled(await open('Ali'));
    await (await mapItem(page, ru['anthem.title'] as string)).click();
    await expect(page.locator('.stage .etch')).toBeVisible();
    await page.locator('.play').click();
    await page.waitForTimeout(600);
    expect(await page.evaluate(() => (window as unknown as { __draws: number }).__draws)).toBe(0);
  });
});
