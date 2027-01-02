// The Home Screen shell and the invite sheet, using a cookie session for QA's made-up Dana.
// Playwright can check the status-bar meta and its lifecycle. SpringBoard paints the actual strip.
import { devices, type Page } from '@playwright/test';
import { test, expect, type Qa } from './fixtures';
import en from '../src/lib/i18n/en';
import kk from '../src/lib/i18n/kk';
import ru from '../src/lib/i18n/ru';

const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789';
const GROUND = { light: '#F2F2F7', dark: '#000000' };
const DIM = { light: '#A9A9AD', dark: '#000000' }; // the light ground under --scrim, 30% black
const KEYBOARD = 300;
type Theme = keyof typeof GROUND;
type Lang = 'en' | 'kk' | 'ru';
const words = { en, kk, ru };
const tr = (lang: Lang, key: keyof typeof ru) => words[lang][key] as string;

test.use({ qaArgs: ['--demo'], userAgent: devices['iPhone 13'].userAgent });

async function start(page: Page, qa: Qa, lang: Lang) {
  await page.addInitScript((language) => {
    Object.defineProperty(navigator, 'standalone', { value: true });
    localStorage.setItem('kb-lang', language);
    localStorage.setItem('kb-open', '1');
    localStorage.setItem('kb-install', '1');
    localStorage.setItem('kb-push-offered', '1');
    // The browser has no phone keyboard. Supply the same change in visual viewport height that the app sees on iOS.
    const real = window.visualViewport!, events = new EventTarget();
    let covered = 0;
    Object.defineProperty(window, 'visualViewport', { value: {
      get width() { return real.width; }, get height() { return real.height - covered; }, offsetTop: 0, offsetLeft: 0,
      get pageTop() { return scrollY; }, pageLeft: 0, scale: 1,
      addEventListener: events.addEventListener.bind(events), removeEventListener: events.removeEventListener.bind(events),
    } });
    (window as unknown as { setKeyboard: (px: number) => void }).setKeyboard = (px) => {
      covered = px;
      events.dispatchEvent(new Event('resize'));
    };
    document.addEventListener('DOMContentLoaded', () => {
      const style = document.createElement('style');
      style.textContent = ':root[data-web]{--safe-bottom:34px}';
      document.head.append(style);
    });
  }, lang);
  expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
  qa.sql(`UPDATE web_sessions SET user_id = 1 WHERE user_id IN (SELECT id FROM users WHERE tg_id = ${2 ** 52});
    UPDATE achievement_levels SET seen = level WHERE user_id = 1;
    UPDATE students SET ms_oid = 'qa-dana' WHERE user_id = 1;`);
  await page.bringToFront();
  await page.goto(qa.url);
  await expect(page.locator('#boot')).toHaveCount(0);
}

async function friends(page: Page, lang: Lang) {
  await page.getByRole('navigation', { name: tr(lang, 'nav.label') }).getByRole('button', { name: new RegExp(`^${tr(lang, 'tab.profile')}`) }).click();
  await page.getByRole('button', { name: new RegExp(`^${tr(lang, 'page.friends')}`) }).first().click();
  const sheet = page.getByRole('dialog', { name: tr(lang, 'page.friends'), exact: true, includeHidden: true });
  await expect(sheet.getByRole('searchbox')).toBeVisible();
  return sheet;
}

const back = (page: Page, lang: Lang) => page.locator('header.bar').getByRole('button', { name: tr(lang, 'web.back'), exact: true });

for (const [width, height] of [[375, 812], [320, 640]] as const) test.describe(`Invite sheet at ${width}`, () => {
  test.use({ viewport: { width, height } });
  for (const lang of ['ru', 'kk', 'en'] as const) test(`one visible sheet, keyboard and Back in ${lang}`, async ({ page, qa }, info) => {
    await start(page, qa, lang);
    const list = await friends(page, lang);
    const search = list.getByRole('searchbox');
    await search.fill('Ali');
    await search.blur();
    await list.getByRole('button', { name: tr(lang, 'fr.add'), exact: true }).click();
    const add = page.getByRole('dialog', { name: tr(lang, 'cap.addFriend'), exact: true });
    await expect(add.locator('.plate .qr svg')).toBeVisible();
    await expect(add.locator('.plate')).toHaveCSS('background-color', 'rgb(255, 255, 255)');
    await expect(page.locator('.sheet:visible')).toHaveCount(1);
    await expect(list).toBeHidden();
    const send = add.getByRole('button', { name: tr(lang, 'fr.send'), exact: true });
    const find = add.getByRole('button', { name: tr(lang, 'fr.find'), exact: true });
    const field = add.getByLabel(tr(lang, 'fr.orUsername'));
    await expect(send).toBeInViewport({ ratio: 1 });
    await expect(find).toBeEnabled();
    const photo = (step: string, covered = 0) => page.screenshot({
      path: `e2e/results/ux/friends-look/${width}-${lang}-${info.project.name}-${step}.png`, animations: 'disabled',
      clip: { x: 0, y: 0, width, height: height - covered },
    });
    if (process.env.PW_WS) await photo('invite');
    await field.tap();
    await field.fill('ali');
    await page.evaluate((px) => (window as unknown as { setKeyboard: (px: number) => void }).setKeyboard(px), KEYBOARD);
    await expect.poll(() => find.evaluate((el) => el.getBoundingClientRect().bottom - window.visualViewport!.height)).toBeLessThanOrEqual(0);
    await expect(field).toBeFocused();
    if (process.env.PW_WS) await photo('keyboard', KEYBOARD);
    await back(page, lang).click();
    await expect(add).toBeHidden();
    await expect(list).toBeVisible();
    await expect(search).toHaveValue('Ali');
  });
});

test('the Home Screen strip follows the dim, Back, a pull, the theme and a page over it', async ({ page, qa }, info) => {
  const theme = info.project.metadata.theme as Theme;
  const other = theme === 'dark' ? 'light' : 'dark';
  // Enough fictional rows for the username handoff to start below the fold.
  qa.sql(Array.from({ length: 18 }, (_, n) => {
    const id = 20 + n;
    return `INSERT INTO users (id, tg_id, tg_first_name, tg_last_name, lang, can_dm, created_at, seen_at, qr_code, card_no)
      SELECT ${id}, ${1000 + id}, 'Fixture', 'Student ${id}', 'en', 1, created_at, seen_at, 'QAQAQAQA${id}', ${id} FROM users WHERE id = 1;
      INSERT INTO students (user_id, student_id, first_name, last_name, email, course, school, consent_version, consent_at, verified_at, synced_at)
      SELECT ${id}, '24B${100000 + id}', 'Fixture', 'Student ${id}', 'fixture${id}@kbtu.kz', 1, school, consent_version, consent_at, verified_at, synced_at FROM students WHERE user_id = 1;
      INSERT INTO friendships (a, b, created_at) VALUES (1, ${id}, 1);`;
  }).join('\n'));
  await page.emulateMedia({ colorScheme: theme, reducedMotion: 'no-preference' });
  // iOS 26 takes the strip's colour from a fixed box at the top edge, there for two frames (lib/statusColor.ts sample)
  await page.addInitScript(() => {
    const seen: string[] = [], early: string[] = [];
    Object.assign(window, { samples: seen, early });
    new MutationObserver((changes) => { for (const c of changes) for (const n of c.addedNodes) if (n instanceof HTMLElement && n.dataset.statusSample) {
      const box = n.getBoundingClientRect();
      seen.push(box.top === 0 && box.width === innerWidth && box.height > 10 && getComputedStyle(n).clipPath === 'inset(0px 0px 8px)' ? n.dataset.statusSample : 'wrong box'); // painted above the capsule only
      if (document.querySelector<HTMLMetaElement>('meta[name="theme-color"]')?.content !== n.dataset.statusSample) early.push(n.dataset.statusSample);
    } }).observe(document, { childList: true, subtree: true });
  });
  await start(page, qa, 'en');
  const metas = page.locator('meta[name="theme-color"]');
  const color = async (expected: string) => {
    await expect.poll(() => metas.evaluateAll((tags) => [...tags.map((tag) => (tag as HTMLMetaElement).content),
      (window as unknown as { samples: string[] }).samples.at(-1)])).toEqual([expected, expected, expected]);
    await expect(page.locator('[data-status-sample]')).toHaveCount(0);
  };
  await expect(page.locator('meta[name="apple-mobile-web-app-status-bar-style"]')).toHaveAttribute('content', 'default');
  await color(GROUND[theme]);
  const original = await metas.first().elementHandle();
  const list = await friends(page, 'en');
  await color(DIM[theme]);
  if (theme === 'light') expect(await original!.evaluate((tag) => tag.isConnected)).toBe(false);
  await list.getByRole('button', { name: en['fr.add'], exact: true }).click();
  const add = page.getByRole('dialog', { name: en['cap.addFriend'], exact: true });
  await expect(add).toBeVisible();
  await color(DIM[theme]);
  await page.emulateMedia({ colorScheme: other });
  await expect(page.locator('html')).toHaveAttribute('data-theme', other);
  await color(DIM[other]);
  await back(page, 'en').click();
  await expect(list).toBeVisible();
  await color(DIM[other]);

  const search = list.getByRole('searchbox');
  await search.fill('Fixture');
  await search.blur();
  const lookup = list.getByRole('button', { name: en['fr.findMore'].replace('{q}', 'Fixture'), exact: true });
  const scroll = list.locator('.body.scroll');
  // the search's answer can still change the rows above: the place counts once the list stands still for half a second
  await expect(async () => {
    await lookup.scrollIntoViewIfNeeded();
    const place = () => scroll.evaluate((el) => `${el.scrollTop} ${el.scrollHeight}`), was = await place();
    await page.waitForTimeout(500);
    expect(await place()).toBe(was);
  }).toPass({ timeout: 10_000 });
  const at = await scroll.evaluate((el) => el.scrollTop);
  expect(at).toBeGreaterThan(0);
  await lookup.click();
  await expect(list).toBeHidden();
  await expect(add.getByPlaceholder('@username')).toHaveValue('Fixture');
  await back(page, 'en').click();
  await expect(list).toBeVisible();
  await expect(search).toHaveValue('Fixture');
  // the end of the list settles by a row's padding as the answer comes: the place is kept, not the pixel
  await expect.poll(async () => Math.abs(await scroll.evaluate((el) => el.scrollTop) - at)).toBeLessThan(24);

  const menu = page.locator('header.bar').getByRole('button', { name: en['web.menu'], exact: true });
  const toFeed = page.locator('header.bar').getByRole('menuitem', { name: en['page.feed'], exact: true });
  await expect(async () => {
    if (await menu.getAttribute('aria-expanded') !== 'true') await menu.click(); // a shut menu's tiles stay laid out, inert
    await toFeed.click({ timeout: 2000 });
  }).toPass({ timeout: 20_000 });
  const feed = page.getByRole('dialog', { name: en['page.feed'], exact: true });
  await expect(feed).toBeVisible();
  await color('#000000');
  await back(page, 'en').click();
  await expect(feed).toBeHidden();
  await color(DIM[other]);
  await back(page, 'en').click();
  await expect(list).toBeHidden();
  await color(GROUND[other]);
  await friends(page, 'en');
  await color(DIM[other]);
  // the strip is told the end of a change while the page is still on its way, and never a colour in between
  const told = await page.evaluate(() => {
    const { samples, early } = window as unknown as { samples: string[]; early: string[] };
    return { samples: [...new Set(samples)], early };
  });
  expect([...Object.values(GROUND), ...Object.values(DIM)]).toEqual(expect.arrayContaining(told.samples));
  expect(told.early).toContain(DIM.light);

  // A pull from the grip goes through the same overlay dismissal as a tap on Back.
  await list.locator('.grip').evaluate((grip) => {
    const box = grip.getBoundingClientRect(), x = box.x + box.width / 2, y = box.y + box.height / 2;
    const pull = (clientY: number) => new Touch({ identifier: 1, target: grip, clientX: x, clientY });
    grip.dispatchEvent(new TouchEvent('touchstart', { bubbles: true, touches: [pull(y)] }));
    grip.dispatchEvent(new TouchEvent('touchmove', { bubbles: true, cancelable: true, touches: [pull(y + 160)] }));
    grip.dispatchEvent(new TouchEvent('touchend', { bubbles: true, changedTouches: [pull(y + 160)] }));
  });
  await expect(list).toBeHidden();
  await color(GROUND[other]);

  // The assistant's drop covers the dim: the strip never turns grey for it.
  const before = await page.evaluate(() => (window as unknown as { samples: string[] }).samples.length);
  await page.getByRole('button', { name: en['as.askAi'], exact: true }).click();
  await expect(page.getByRole('dialog', { name: en['as.title'], exact: true })).toBeVisible();
  await color(GROUND[other]);
  expect(await page.evaluate((n) => (window as unknown as { samples: string[] }).samples.slice(n), before)).not.toContain('#A9A9AD');
});
