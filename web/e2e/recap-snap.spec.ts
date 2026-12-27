// The semester recap as pictures for a person to look at (e2e/results/ux/recap, the artifacts `ux-*`): the Afisha's
// door, every page and the picture that is shared, in both themes (the snap-* projects: motion reduced, so the particles
// stand still): at 375 px a student with everything and one with almost nothing; at 320 px each language, a large text
// size, and a guest. Nothing is compared; only that no page runs off the side.
import { mkdirSync, writeFileSync } from 'node:fs';
import { test, expect } from './fixtures';
import { enter, openRecap, OUT, type Kind } from './recap';

const SHORT = { width: 320, height: 568 };
/** every size token doubled, as e2e/a11y.spec.ts has it: 200% */
const LARGE = `:root { --fs-title: 68px; --fs-sec: 44px; --fs-card: 34px; --fs-body: 30px; --fs-sub: 26px; --fs-cap: 24px;
  --fs-micro: 22px; --fs-t1: 56px; --fs-t3: 40px; --fs-row: 34px; --fs-tab: 21px; }`;
const CASES: { name: string; kind: Kind; lang?: string; short?: boolean; large?: boolean }[] = [
  { name: 'rich', kind: 'rich' }, { name: 'empty', kind: 'empty' },
  { name: '320-ru', kind: 'rich', short: true }, { name: '320-kk', kind: 'rich', lang: 'kk', short: true }, { name: '320-en', kind: 'rich', lang: 'en', short: true },
  { name: '320-large-ru', kind: 'rich', short: true, large: true }, { name: '320-large-kk', kind: 'empty', lang: 'kk', short: true, large: true },
  { name: '320-guest', kind: 'guest', short: true },
];

for (const { name: what, kind, lang, short, large } of CASES) test(`the recap: ${what}`, async ({ page, qa, open }, info) => {
  if (short) await page.setViewportSize(SHORT);
  if (kind === 'guest') qa.sql('UPDATE students SET manual = 1 WHERE user_id = 2'); // Ali, typed in and not confirmed: nobody's student
  await openRecap(page, qa, open, kind, lang);
  mkdirSync(OUT, { recursive: true });
  const name = `${what}-${info.project.metadata.theme}`;
  let n = 0;
  const shot = async () => {
    await page.waitForTimeout(350);
    await page.screenshot({ path: `${OUT}/${name}-${String(n++).padStart(2, '0')}.png`, animations: 'disabled' });
    expect.soft(await page.locator('.recap .page').evaluate((el) => el.scrollWidth - el.clientWidth), `page ${n} keeps its width`).toBeLessThanOrEqual(1);
  };
  await expect(page.locator('.rdoor')).toBeVisible();
  if (large) await page.addStyleTag({ content: LARGE });
  if (kind !== 'empty') await page.screenshot({ path: `${OUT}/door-${name}.png` });
  await enter(page);
  const next = page.locator('.recap .next');
  for (; await next.count(); await next.click()) await shot();
  if (kind === 'guest') {
    await expect(page.locator('.recap .say')).toBeVisible();
    await shot();
    return;
  }
  const poster = page.locator('.recap .poster img');
  await expect(poster).toBeVisible();
  await expect(page.locator('.recap .acts button').first()).toBeVisible();
  await shot();
  // the picture itself, as it leaves the phone
  const jpeg = await poster.evaluate((img: HTMLImageElement) => {
    const cv = document.createElement('canvas');
    cv.width = img.naturalWidth; cv.height = img.naturalHeight;
    cv.getContext('2d')!.drawImage(img, 0, 0);
    return cv.toDataURL('image/jpeg', 0.92).split(',')[1];
  });
  writeFileSync(`${OUT}/${name}-poster.jpg`, Buffer.from(jpeg, 'base64'));
});

test('the recap with nothing to tell says so', async ({ page, qa, open }) => {
  await openRecap(page, qa, open, 'none');
  await page.locator('.rdoor').click();
  await expect(page.locator('.recap .say')).toBeVisible();
  await page.screenshot({ path: `${OUT}/none-${test.info().project.metadata.theme}.png` });
});
