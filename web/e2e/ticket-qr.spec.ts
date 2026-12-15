// Actual ticket pixels through the same ZXing reader as QrCam, including dots, rounded eyes and the logo tile.
// Visible phone check: xvfb-run -a npx playwright test e2e/ticket-qr.spec.ts --headed --workers=1 --project='chromium-*'
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { prepareZXingModule, readBarcodes } from 'zxing-wasm/reader';
import { test, expect } from './fixtures';
import { qrInk } from '../src/lib/color';

const require = createRequire(import.meta.url);
prepareZXingModule({ overrides: { wasmBinary: Uint8Array.from(readFileSync(require.resolve('zxing-wasm/reader/zxing_reader.wasm'))).buffer } });

const cases = [
  { name: 'teal', tint: '#16a394', base: '#16a394', slug: 'open-mic' },
  { name: 'rose', tint: '#e85476', base: '#e85476', slug: 'open-mic' },
  { name: 'yellow', tint: '#ffe45c', base: '#ffe45c', slug: 'open-mic' },
  { name: 'knights', tint: '#16a394', base: '#143270', slug: 'kbtuknights' },
  { name: 'shade', tint: '#16a394', base: '#EDE0CC', slug: 'shadekbtu' },
];

for (const sample of cases) test(`ticket QR follows ${sample.name}`, async ({ qa, page, open }, info) => {
  // Made-up people and ticket codes only. A deliberately mismatched tint tests the club's override.
  qa.sql(`UPDATE events SET tint = '${sample.tint}' WHERE id = 2;
    UPDATE orgs SET slug = '${sample.slug}' WHERE id = 1;
    UPDATE registrations SET ticket_code = '2-AB23', checked_in_at = NULL WHERE event_id = 2 AND user_id = 2;`);
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'en'));
  const phone = await open('Ali', { path: '/?startapp=tk_2' });
  await page.bringToFront();
  const ticket = page.locator('.pass[role="group"]'), plate = ticket.locator('.qrbox');
  await expect(plate.locator('.qr > svg')).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.visibilityState)).toBe('visible');
  await page.evaluate(() => document.fonts.ready);
  // Wait for the opening motion and each image, without freezing requestAnimationFrame.
  await plate.scrollIntoViewIfNeeded();
  await expect.poll(() => ticket.evaluate((el) => [...el.querySelectorAll('img')].every((img) => img.complete))).toBe(true);
  const ink = qrInk(sample.base);
  expect(await plate.locator('stop').evaluateAll((stops) => stops.map((s) => s.getAttribute('stop-color')))).toEqual([ink, ink]);
  const rgb = 'rgb(' + [1, 3, 5].map((i) => parseInt(ink.slice(i, i + 2), 16)).join(', ') + ')';
  await expect(plate.locator('.appmark')).toHaveCSS('background-color', rgb);
  await expect(plate.locator('.appmark')).toHaveCSS('background-image', 'none');
  await expect(plate).toHaveCSS('background-color', 'rgb(255, 255, 255)');
  // Locator screenshots wait for layout stability; decode the displayed pixels, including the moving sheen.
  const png = await plate.screenshot();
  const found = await readBarcodes(png, { formats: ['QRCode'], textMode: 'Plain' });
  expect(found.map((r) => r.text)).toEqual(['KBTUAB23']);
  await phone.look(`ticket-${sample.name}`);
  await page.screenshot({ path: info.outputPath(`ticket-${sample.name}-${info.project.name}.png`) });

  if (sample.name === 'shade') {
    // A missing club image falls back to the app mark, on the same ticket ink.
    await plate.locator('.appmark img').evaluate((img) => img.dispatchEvent(new Event('error')));
    await expect(plate.locator('.appmark img')).toHaveCount(0);
    await expect(plate.locator('.appmark')).toHaveCSS('background-color', rgb);
    const fallback = await readBarcodes(await plate.screenshot(), { formats: ['QRCode'], textMode: 'Plain' });
    expect(fallback.map((r) => r.text)).toEqual(['KBTUAB23']);
  }
});
