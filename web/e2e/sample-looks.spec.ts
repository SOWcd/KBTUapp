// TEMP, deleted before this PR is ready. The sample looks (lib/awards.ts SAMPLE_LOOKS), for a person to pick one from: CI's artifact `samples`. The server
// knows none of them, so no card carries one; here the test answers for the server (a card's `skin`), the only way one
// is ever drawn. Each on every place that draws a badge: my card on Profile (card-a, card-b: the card alone, at 3x), its back,
// its full-screen QR, someone else's card with the medallion, the light theme, 320 px; still, under reduced motion.
import type { Locator, Page } from '@playwright/test';
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

test.use({ deviceScaleFactor: 3, reducedMotion: 'reduce' });

const LOOKS = ['autograph'] as const;
const DIR = 'e2e/results/samples';
const tr = (k: keyof typeof en) => en[k] as string;

/** the card's own pictures decoded (the page's lazy ones below it never are) and its entrance over */
async function still(page: Page, hang: Locator) {
  await hang.evaluate((el) => Promise.race([new Promise((ok) => setTimeout(ok, 4000)),
    Promise.all([document.fonts.ready, ...[...el.querySelectorAll('img')].map((i) => i.decode().catch(() => { /* a broken one fails the test's own checks */ }))])]));
  await page.waitForTimeout(1200);
}

/** the lanyard and its card alone on the page's ground: everything else unseen while the picture is taken */
async function alone(page: Page, hang: Locator, path: string) {
  const clip = (await hang.boundingBox())!; // taken first, and the page's own picture cut to it: an element's waits for one in sight under a hidden parent
  const css = await page.addStyleTag({ content: 'body * { visibility: hidden; } .hang, .hang * { visibility: visible; }' });
  await page.screenshot({ path, clip });
  await css.evaluate((el) => el.remove());
}

async function profile(page: Page, look: string): Promise<Locator> {
  await page.locator('nav.nav').getByRole('button', { name: tr('tab.profile') }).click();
  const hang = page.locator(`.hang.${look}`);
  await expect(hang).toBeVisible();
  await still(page, hang);
  return hang;
}

test('the sample looks on every place that draws a badge', async ({ open, page, qa }, info) => {
  test.skip(info.project.name !== 'chromium-375-dark', 'pictures for a person: one browser');
  test.setTimeout(300_000);
  await page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'en'); } catch { /* storage blocked */ } });
  let skin: string = LOOKS[0];
  let long = false; // a long name and school line, the narrowest phone's worst case
  // the server's answer with the sample as the card's look: mine (/api/me, my own card) and anyone's (/api/users/N)
  await page.route(/\/api\/(me|users\/\d+)(\?.*)?$/, async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({ response });
    await route.fulfill({ response, json: { ...await response.json(), skin, ...(long ? { name: 'Longname Verylongsurname-Evenlonger', realName: null, course: 4, school: 'Faculty of Very Long School Names and Sciences', city: 'almaty' } : {}) } });
  });

  // one phone for all of it (a second `open` is another phone, without the answers above): the app again by its link
  const dark = { tgWebAppThemeParams: JSON.stringify({ bg_color: '#000000', text_color: '#ffffff' }) };
  const launch = async (path: string) => { await page.goto('about:blank'); await page.goto(qa.link('Ali', { ...dark, path })); };
  const p = await open('Ali', { path: '/?startapp=u_3' });
  for (const [i, look] of LOOKS.entries()) {
    const n = 'card';
    skin = look;
    // someone else's card, by their link: the medallion in its corner
    if (i) await launch('/?startapp=u_3');
    const sheet = page.getByRole('dialog', { name: tr('cap.person') });
    const theirs = sheet.locator(`.hang.${look}`);
    await expect(theirs).toBeVisible();
    await still(page, theirs);
    await p.look(`sample ${look}: someone's card`);
    await alone(page, theirs, `${DIR}/person.png`);
    await p.back.press();
    await expect(sheet).toBeHidden();

    // mine on Profile, then its back and the full-screen QR
    const hang = await profile(page, look);
    await p.look(`sample ${look}: my card`);
    await alone(page, hang, `${DIR}/card.png`);
    await hang.locator('.badge .lan-key').click();
    await expect(hang.locator('.back .plate')).toBeVisible();
    await still(page, hang);
    await alone(page, hang, `${DIR}/back.png`);
    await hang.locator('.back .plate').click();
    await expect(page.locator('.stage .plate')).toBeInViewport();
    await still(page, page.locator('.stage'));
    await p.look(`sample ${look}: my QR`);
    await page.screenshot({ path: `${DIR}/qr.png` });
    await p.back.press();
    await expect(page.locator('.stage')).toHaveCount(0);

    // 320 px, then the light theme (the person's own pick, kept on the device)
    await page.setViewportSize({ width: 320, height: 640 });
    await launch('/');
    await alone(page, await profile(page, look), `${DIR}/w320.png`);
    long = true;
    await launch('/');
    await alone(page, await profile(page, look), `${DIR}/w320-long.png`);
    await page.setViewportSize({ width: 375, height: 812 });
    await launch('/');
    await alone(page, await profile(page, look), `${DIR}/long.png`);
    long = false;
    await page.setViewportSize({ width: 375, height: 812 });
    await page.evaluate(() => localStorage.setItem('kb-theme', 'light'));
    await launch('/');
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    await alone(page, await profile(page, look), `${DIR}/light.png`);
    await page.evaluate(() => localStorage.removeItem('kb-theme'));
  }
});
