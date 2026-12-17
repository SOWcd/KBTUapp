// The campus map's ring (screens/map/mapDoor.ts): opened from the places menu, the map opens out of that button behind
// a lit ring and closes back into it, the button catching the ring. The test holds the door's animations and sets
// their time itself, so each frame is a known moment; the frames go side by side into e2e/results/mapring (CI's
// artifact `mapring-<n>`) for a person to look at, nothing compared.
import { mkdirSync } from 'node:fs';
import { test, expect, mapItem } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/mapring';
type Held = { held: Animation[] };

for (const theme of ['dark', 'light'] as const) test(`the campus map opens out of its button in a ring and closes back into it (${theme})`, async ({ page, open }) => {
  const phone = await open('Ali');
  // the map's "free now" rooms are off on this server: it answers 404 by design (client.ts mapRooms)
  phone.allow(/\/api\/map\/rooms 404$/);
  phone.allow(/status of 404 \(Not Found\)$/);
  await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, theme);
  await page.evaluate(() => {
    const animate = Element.prototype.animate, held: Animation[] = ((window as unknown as Held).held = []);
    Element.prototype.animate = function (this: Element, ...a: Parameters<typeof animate>) {
      const an = animate.apply(this, a);
      if (this.matches('.panel, .stage, [class^="map-"]')) { an.pause(); held.push(an); }
      return an;
    };
  });
  const at = (ms: number) => page.evaluate((t) => { for (const a of (window as unknown as Held).held) a.currentTime = t; }, ms);
  const end = () => page.evaluate(() => { for (const a of (window as unknown as Held).held.splice(0)) a.finish(); });
  let frames: Buffer[] = [];
  const snap = async (ms?: number) => { if (ms !== undefined) await at(ms); frames.push(await page.screenshot()); };
  const strip = async (name: string) => {
    const sheet = await page.context().newPage();
    await sheet.setViewportSize({ width: frames.length * 196 + 8, height: 424 });
    await sheet.setContent(`<body style="margin:8px;background:#777;display:flex;gap:8px">${frames.map((f) => `<img width="188" src="data:image/png;base64,${f.toString('base64')}">`).join('')}`);
    mkdirSync(OUT, { recursive: true });
    await sheet.screenshot({ path: `${OUT}/${name}-${theme}.png` });
    await sheet.close();
    frames = [];
  };
  const ring = page.locator('.map-ring'), stage = page.locator('.stage');

  await (await mapItem(page, ru['map.open'] as string)).click();
  await expect(ring).toHaveCount(3); // the line and its two steps of glow
  await page.waitForTimeout(400); // the menu gone, the nav away
  for (const ms of [0, 50, 110, 180, 270, 400]) await snap(ms);
  await end();
  await expect(ring).toHaveCount(0);
  await expect(stage).toBeVisible();
  await page.waitForTimeout(400);
  await snap(); // the map at rest
  await strip('open');

  await phone.back.press();
  await expect(ring).toHaveCount(3);
  await page.waitForTimeout(400); // the nav back
  for (const ms of [0, 140, 230, 310, 380, 440]) await snap(ms);
  await end();
  await expect(stage).toHaveCount(0);
  await expect(ring).toHaveCount(0);
  await expect(page.locator('.map-glow')).toHaveCount(1); // the button caught it
  for (const ms of [0, 160, 380]) await snap(ms);
  await end();
  await expect(page.locator('.map-glow, .map-halo')).toHaveCount(0);
  await snap(); // Today as it was
  await strip('close');
});
