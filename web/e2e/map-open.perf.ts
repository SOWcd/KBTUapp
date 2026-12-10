// The campus map's opening, timed on the built app with the sheets' config (the same probe on either revision):
//   xvfb-run -a npx playwright test -c sheet-open.config.ts map-open
// From the click: the panel's first frame, its opening animation over, MapLibre idle (its own tiles and labels drawn:
// the sharp stand-in quarters go then), and how the main thread kept up meanwhile (frames it made, its longest gap).
import { test, expect, mapItem } from './fixtures';
import ru from '../src/lib/i18n/ru';

test('the campus map: tap to open, to loaded', async ({ page, open }, info) => {
  const phone = await open('Ali');
  // the map's "free now" rooms are off on this server: it answers 404 by design (client.ts mapRooms)
  phone.allow(/\/api\/map\/rooms 404$/);
  phone.allow(/status of 404 \(Not Found\)$/);
  await page.bringToFront();
  await page.waitForTimeout(5000); // the idle warm-up (lib/map.ts warmMap), as on a phone a moment after the launch
  const button = await mapItem(page, ru['map.open'] as string); // the menu first: the tap timed is the one on the map
  await expect(button).toBeVisible();
  const r = await button.evaluate((b: HTMLElement) => new Promise<Record<string, number>>((resolve) => {
    b.addEventListener('click', () => {
      const t0 = performance.now();
      let last = t0, first = 0, opened = 0, frames = 0, worst = 0;
      const frame = (now: number) => {
        const panel = document.querySelector<HTMLElement>('.stage')?.parentElement;
        if (!opened) { frames++; worst = Math.max(worst, now - last); }
        last = now;
        if (panel && !first) first = now - t0;
        else if (panel && !opened && !panel.getAnimations().length) opened = now - t0;
        if (opened && document.querySelector('.maplibregl-canvas') && !document.querySelector('.first .q'))
          resolve({ firstFrameMs: first, openedMs: opened, loadedMs: now - t0, frames, expectedFrames: Math.round(opened / (1000 / 60)), worstGapMs: worst });
        else requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    }, { capture: true, once: true });
    b.click();
  }));
  const result = Object.fromEntries(Object.entries(r).map(([k, v]) => [k, Math.round(v)]));
  console.log(`MAPOPEN ${JSON.stringify({ profile: info.project.name, run: info.repeatEachIndex + 1, ...result })}`);
  await info.attach('map-open.json', { body: JSON.stringify(result), contentType: 'application/json' });
  expect(r.loadedMs).toBeGreaterThan(0);
});
