// The Afisha's first card and its poster (ds/HeroCard `shape`), in both engines: a wide poster is the card's top, uncut,
// edge to edge, the words right under it; a tall one fills the whole card inside the half-screen cap.
import { test, expect, settled } from './fixtures';

for (const [name, w, h] of [['wide', 1600, 900], ['tall', 900, 1600]] as const) test(`the first card is filled by a ${name} poster`, async ({ open, page }) => {
  const cover = { url: `fx/${name}.svg`, thumb: `fx/${name}.svg`, w, h, blur: '', color: '#303030' };
  await page.route((u) => u.pathname.endsWith(`/fx/${name}.svg`), (route) => route.fulfill({ contentType: 'image/svg+xml',
    body: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}"><rect width="${w}" height="${h}" fill="#804020"/></svg>` }));
  await page.route((u) => u.pathname === '/api/events', async (route) => {
    const r = await route.fetch();
    await route.fulfill({ response: r, json: ((await r.json()) as object[]).map((e) => ({ ...e, cover })) });
  });
  await settled(await open('Ali'));
  const card = page.locator('.heroes .hc').first(), img = card.locator('.back img, .top img');
  await expect(img).toBeVisible();
  const c = (await card.boundingBox())!, i = (await img.boundingBox())!, words = (await card.locator('.words').boundingBox())!;
  expect(Math.abs(i.x - c.x) + Math.abs(i.width - c.width), 'edge to edge').toBeLessThanOrEqual(1);
  expect(Math.abs(i.y - c.y), 'from the card\'s top').toBeLessThanOrEqual(1);
  expect(c.height, 'the card stays within 55% of the screen').toBeLessThanOrEqual(page.viewportSize()!.height * 0.55 + 1);
  if (name === 'wide') {
    expect(i.width / i.height, 'uncut').toBeCloseTo(w / h, 1);
    expect(Math.abs(words.y - (i.y + i.height)), 'the words right under it').toBeLessThanOrEqual(1);
  } else expect(i.height, 'down to the card\'s foot').toBeGreaterThanOrEqual(c.height - 1);
});
