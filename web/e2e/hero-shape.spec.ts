// The Afisha's first card takes its poster's shape (ds/HeroCard `shape`), in both engines: a wide poster stands at the
// card's full width with no empty bands above and under it; a tall one stays whole inside the half-screen cap.
import { test, expect, settled } from './fixtures';

for (const [name, w, h] of [['wide', 1600, 900], ['tall', 900, 1600]] as const) test(`the first card holds a ${name} poster whole`, async ({ open, page }) => {
  const cover = { url: `fx/${name}.svg`, thumb: `fx/${name}.svg`, w, h, blur: '', color: '#303030' };
  await page.route((u) => u.pathname.endsWith(`/fx/${name}.svg`), (route) => route.fulfill({ contentType: 'image/svg+xml',
    body: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}"><rect width="${w}" height="${h}" fill="#804020"/></svg>` }));
  await page.route((u) => u.pathname === '/api/events', async (route) => {
    const r = await route.fetch();
    await route.fulfill({ response: r, json: ((await r.json()) as object[]).map((e) => ({ ...e, cover })) });
  });
  await settled(await open('Ali'));
  const card = page.locator('.heroes .hc').first(), img = card.locator('.top img');
  await expect(img).toBeVisible();
  const c = (await card.boundingBox())!, i = (await img.boundingBox())!, words = (await card.locator('.words').boundingBox())!;
  expect(i.width / i.height, 'the poster keeps its shape').toBeCloseTo(w / h, 1);
  expect(i.y, 'inside the card').toBeGreaterThanOrEqual(c.y);
  expect(i.y + i.height, 'above the words').toBeLessThanOrEqual(words.y + 1);
  expect(c.height, 'the card stays within 55% of the screen').toBeLessThanOrEqual(page.viewportSize()!.height * 0.55 + 1);
  if (name === 'wide') {
    expect(c.width - i.width, 'as wide as the card allows').toBeLessThanOrEqual(26);
    expect(words.y - (i.y + i.height), 'no empty band under it').toBeLessThanOrEqual(14);
  }
});
