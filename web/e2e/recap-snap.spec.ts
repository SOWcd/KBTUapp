// The semester recap as pictures for a person to look at (e2e/results/ux/recap, the artifacts `ux-*`): the Afisha's
// door, then every page of both looks and the picture that is shared, for a student with everything and one with
// almost nothing, in both themes (the snap-* projects: 375 px, motion reduced, so the particles stand still).
// Nothing is compared.
import { mkdirSync, writeFileSync } from 'node:fs';
import { test, expect } from './fixtures';
import { enter, openRecap, OUT, slide, STUDENTS, type Kind } from './recap';

for (const look of ['a', 'b'] as const) for (const kind of Object.keys(STUDENTS) as Kind[]) test(`the recap, look ${look}, a student with ${kind} facts`, async ({ page, qa, open }, info) => {
  await openRecap(page, qa, open, look, kind);
  mkdirSync(OUT, { recursive: true });
  const name = `${look}-${kind}-${info.project.metadata.theme}`;
  let n = 0;
  const shot = async () => { await page.waitForTimeout(350); await page.screenshot({ path: `${OUT}/${name}-${String(n++).padStart(2, '0')}.png`, animations: 'disabled' }); };
  await expect(page.locator('.rdoor')).toBeVisible();
  if (look === 'a' && kind === 'rich') await page.screenshot({ path: `${OUT}/door-${info.project.metadata.theme}.png` });
  await enter(page);
  const poster = page.locator('.recap .poster img');
  if (look === 'a') {
    const next = page.locator('.recap .next');
    for (; await next.count(); await next.click()) await shot();
  } else {
    const cards = await page.locator('.recap .card').count();
    for (let k = 0; k < cards; k++) { await slide(page, k); if (k === cards - 1) await expect(poster).toBeVisible(); await shot(); }
  }
  await expect(poster).toBeVisible();
  await expect(page.locator('.recap .acts button').first()).toBeVisible();
  if (look === 'a') await shot();
  // the picture itself, as it leaves the phone
  const jpeg = await poster.evaluate((img: HTMLImageElement) => {
    const cv = document.createElement('canvas');
    cv.width = img.naturalWidth; cv.height = img.naturalHeight;
    cv.getContext('2d')!.drawImage(img, 0, 0);
    return cv.toDataURL('image/jpeg', 0.92).split(',')[1];
  });
  writeFileSync(`${OUT}/${name}-poster.jpg`, Buffer.from(jpeg, 'base64'));
});
