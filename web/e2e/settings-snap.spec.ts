// Settings at 375 and 320 px in both themes (the snap-* projects): the list as it opens and its end. Saved as review
// artifacts (e2e/results/ux: looked at, never compared, never committed). Checks what it is for: at 375 notifications,
// language and theme are on the screen the moment Settings opens, with no scroll.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';
import kk from '../src/lib/i18n/kk';
import type { Page } from '@playwright/test';

const s = (k: keyof typeof ru) => ru[k] as string;

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) test.describe(`${width}: Settings`, () => {
  test.use({ viewport: { width, height }, deviceScaleFactor: 2 });
  test('the list and its end', async ({ open }, info) => {
    const p = await settled(await open('Ali', { path: '/' }));
    const page = p.page, theme = info.project.metadata.theme as string;
    const save = async (step: string) => {
      await page.clock.fastForward(5000);
      await p.look(`${width} settings ${step}`);
      if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/${width}-${step}-${theme}.png`, animations: 'disabled' });
    };
    await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.profile'), exact: true }).click();
    await page.getByRole('button', { name: s('me.settings'), exact: true }).click();
    const list = page.getByRole('region', { name: s('me.settings'), exact: true });
    await expect(list.getByText(s('set.about'))).toBeVisible();
    await page.clock.fastForward(5000);
    if (width === 375) for (const k of ['me.notifications', 'me.guestLang', 'me.guestTheme'] as const)
      await expect(list.getByText(s(k), { exact: true }).first(), `${k} is on the first screen`).toBeInViewport({ ratio: 1 });
    await save('settings');
    await list.getByRole('radiogroup', { name: s('me.guestTheme') }).scrollIntoViewIfNeeded();
    await save('picks');
    await list.getByRole('button').last().scrollIntoViewIfNeeded();
    await save('end');
  });
});

// Every settings page as review pictures (e2e/results/ux/settings, the CI artifact `ux-*`; never compared): at 375 each
// page in Russian, then Notifications and Privacy in Kazakh and at 200% text; at 320 those two in Russian. A page longer
// than the screen is taken screen by screen (-2, -3). Pages are reached by their rows' names, so the same test takes
// the pictures before and after a redesign.

const BIG = `:root { --fs-title: 68px; --fs-sec: 44px; --fs-card: 34px; --fs-body: 30px; --fs-sub: 26px; --fs-cap: 24px;
  --fs-micro: 22px; --fs-t1: 56px; --fs-t3: 40px; --fs-row: 34px; --fs-tab: 21px; }`; // e2e/a11y.spec.ts bigText
const esc = (x: string) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

for (const [width, height] of WIDTHS) test.describe(`${width}: Settings' pages`, () => {
  test.use({ viewport: { width, height }, deviceScaleFactor: 2 });
  test('every page, as pictures', async ({ open }, info) => {
    test.setTimeout(180_000);
    const p = await settled(await open('Ali', { path: '/' }));
    const page: Page = p.page, theme = info.project.metadata.theme as string;
    let d: Record<string, unknown> = ru;
    const w = (k: keyof typeof ru) => (d[k] as string).replace(/\u00ad/g, ''); // soft hyphens aren't in the accessible names
    const row = (k: keyof typeof ru) => page.getByRole('button', { name: new RegExp(`^${esc(w(k))}`) }).last();
    const shoot = async (name: string, k: keyof typeof ru) => {
      const pane = page.getByRole('region', { name: w(k), exact: true }).last();
      await expect(pane).toBeVisible();
      await page.clock.fastForward(1500);
      for (let i = 1; i <= 4; i++) {
        if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/settings/${width}-${name}${i > 1 ? `-${i}` : ''}-${theme}.png`, animations: 'disabled' });
        const more = await pane.evaluate((el) => { const left = el.scrollHeight - el.clientHeight - el.scrollTop; el.scrollTop += el.clientHeight * 0.8; return left > 8; });
        if (!more) break;
        await page.clock.fastForward(300);
      }
    };
    const back = async () => { await p.back.press(); await page.clock.fastForward(1500); };
    // a page a row opens, taken, then Back; a row that is not there (no such data) is skipped
    const visit = async (name: string, k: keyof typeof ru, title: keyof typeof ru = k, inside?: () => Promise<void>) => {
      if (!(await row(k).count())) return;
      await row(k).click();
      await shoot(name, title);
      await inside?.();
      await back();
    };
    await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.profile'), exact: true }).click();
    await page.getByRole('button', { name: s('me.settings'), exact: true }).click();
    await expect(page.getByRole('region', { name: s('me.settings'), exact: true })).toBeVisible();
    await page.clock.fastForward(5000);

    await visit('notifications', 'me.notifications');
    await visit('privacy', 'set.privacy', 'set.privacy', width === 375 ? () => visit('who-sees', 'set.whoSees', 'cap.visibility') : undefined);
    if (width !== 375) return;
    await visit('about-me', 'set.aboutMe', 'set.aboutMe', async () => {
      await visit('name', 'set.name');
      await visit('school', 'look.school');
      await visit('city', 'pd.city');
    });
    await visit('about', 'set.about', 'cap.about');
    await visit('support', 'set.donate', 'cap.support');

    // the two named pages at 200% text, then in Kazakh
    const big = await page.addStyleTag({ content: BIG });
    await visit('notifications-big', 'me.notifications');
    await visit('privacy-big', 'set.privacy');
    await big.evaluate((el) => (el as HTMLElement).remove());
    const langs = page.getByRole('radiogroup', { name: s('me.guestLang') });
    await langs.scrollIntoViewIfNeeded();
    await langs.getByRole('radio', { name: '\u049a\u0430\u0437\u0430\u049b\u0448\u0430', exact: true }).click();
    d = kk;
    await expect(page.getByRole('region', { name: w('me.settings'), exact: true })).toBeVisible();
    await page.clock.fastForward(5000);
    await visit('notifications-kk', 'me.notifications');
    await visit('privacy-kk', 'set.privacy');
    await page.getByRole('radiogroup', { name: w('me.guestLang') }).getByRole('radio', { name: '\u0420\u0443\u0441\u0441\u043a\u0438\u0439', exact: true }).click(); // the server keeps the language: left as it was found
    await page.clock.fastForward(2000);
  });
});

// Support as it stands on the web: a number to transfer to (a made-up one), the banks, a medal of the second level
test("Support with a bank number and a medal, to look at", async ({ open }, info) => {
  const p = await open('Ali', { path: '/' }), page = p.page, theme = info.project.metadata.theme as string;
  const more = (path: string, extra: object) => page.route((u) => u.pathname === path, async (route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    const r = await route.fetch();
    await route.fulfill({ response: r, json: { ...await r.json(), ...extra } });
  });
  await more('/api/me', { donate: '+77000000000' });
  await more('/api/donate', { total: 7500, tier: 2 });
  await page.reload();
  await settled(p);
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.profile'), exact: true }).click();
  await page.getByRole('button', { name: s('me.settings'), exact: true }).click();
  await page.clock.fastForward(5000);
  await page.getByRole('button', { name: s('set.donate') }).click();
  const pane = page.getByRole('region', { name: s('cap.support'), exact: true }).last();
  await expect(pane.getByText('+7 (700) 000 00 00')).toBeVisible();
  for (const [width, height] of WIDTHS) {
    await page.setViewportSize({ width, height });
    await page.clock.fastForward(1500);
    for (const end of [false, true]) {
      await pane.evaluate((el, end) => { el.scrollTop = end ? el.scrollHeight : 0; }, end);
      await page.clock.fastForward(300);
      if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/settings/${width}-support-bank${end ? '-2' : ''}-${theme}.png`, animations: 'disabled' });
    }
    await p.look(`${width} support with a bank`);
  }
});
