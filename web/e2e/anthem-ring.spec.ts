// The anthem's ring (screens/sheets/anthemRing.ts): it comes out of nothing with no step in its light, moves before the
// first play and in a pause, comes to rest when left alone, draws nothing out of sight and gives the graphics back as
// the sheet goes. The song is a stand-in: the test browser has no AAC.
import { test, expect, settled, mapItem } from './fixtures';
import { song } from './anthem';
import ru from '../src/lib/i18n/ru';

type Win = { __draws: number; __lum: number[]; __band: number[]; __gl: WebGLRenderingContext };

test('the anthem: the ring comes with no step, lives before the play and in a pause, and is freed', async ({ page, open }) => {
  await song(page);
  const p = await settled(await open('Ali'));
  const draws = async (ms = 600) => { const n = () => page.evaluate(() => (window as unknown as { __draws: number }).__draws), was = await n(); await page.waitForTimeout(ms); return (await n()) - was; };
  await (await mapItem(page, ru['anthem.title'] as string)).click();
  const sheet = page.getByRole('dialog', { name: ru['anthem.title'] as string }), play = sheet.locator('.play');
  await expect(play).toBeVisible();
  // its coming: from nothing, by its own frames (no fade of the canvas over it), no two neighbours a step apart
  await expect.poll(() => page.evaluate(() => (window as unknown as Win).__lum.length)).toBeGreaterThan(40);
  const lum = await page.evaluate(() => (window as unknown as Win).__lum), full = Math.max(...lum);
  expect(full, 'the ring is drawn').toBeGreaterThan(0);
  expect(lum[0] / full, 'its first frame is next to nothing').toBeLessThan(0.1);
  expect(Math.max(...lum.slice(1).map((x, i) => Math.abs(x - lum[i]))) / full, 'no jump between two frames').toBeLessThan(0.2);
  expect(await sheet.locator('canvas').evaluate((c) => c.getAnimations().length + (getComputedStyle(c).opacity === '1' ? 0 : 1)), 'the canvas itself never fades').toBe(0);
  // before the first play it moves
  const band = () => page.evaluate(() => (window as unknown as Win).__band), was = await band();
  expect(await draws(), 'before the first play').toBeGreaterThan(2);
  expect((await band()).some((x, i) => Math.abs(x - was[i]) > 8), 'the picture changed').toBe(true);
  await play.click();
  await page.waitForTimeout(500);
  expect(await draws(), 'playing').toBeGreaterThan(2);
  await sheet.locator('.ln').nth(1).click();
  await expect(sheet.locator('.ln.now')).toHaveAttribute('data-i', '1');
  await play.click();
  await page.waitForTimeout(300);
  expect(await draws(), 'paused').toBeGreaterThan(0);
  // A pause lets the ring settle, then releases the frame loop. The old lights kept moving indefinitely.
  await expect.poll(() => draws(500), { timeout: 8000 }).toBe(0);
  expect(await sheet.locator('.aura').evaluate((el) => el.getAnimations({ subtree: true }).some((a) => a.playState === 'running')),
    'paused lights do not keep the compositor busy').toBe(false);
  await play.click();
  await sheet.locator('.rnd').nth(1).click(); // to the background: the song goes on, the ring does not
  await expect(sheet).toHaveCount(0);
  expect(await draws(), 'in the background').toBe(0);
  expect(await page.evaluate(() => (window as unknown as Win).__gl.isContextLost()), 'the context is given back').toBe(true);
  await p.look('anthem in the background');
});

test('the anthem: left alone, the ring comes to rest; a touch wakes it', async ({ page, open }) => {
  await song(page);
  await page.clock.install();
  await settled(await open('Ali'));
  const n = () => page.evaluate(() => (window as unknown as Win).__draws);
  await (await mapItem(page, ru['anthem.title'] as string)).click();
  await expect.poll(n).toBeGreaterThan(0);
  await page.clock.fastForward(31_000);
  await expect.poll(async () => { const was = await n(); await page.waitForTimeout(500); return (await n()) - was; }, { timeout: 15_000 }).toBe(0);
  await page.getByRole('dialog', { name: ru['anthem.title'] as string }).locator('.hd').dispatchEvent('pointerdown');
  await expect.poll(async () => { const was = await n(); await page.waitForTimeout(500); return (await n()) - was; }).toBeGreaterThan(0);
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
