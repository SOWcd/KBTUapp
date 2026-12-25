// The app's frame while it moves: a tap goes to what is seen under the finger, and what flies is what was touched.
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;

test('a tap on the hero card flies its poster, not the frosted copy behind it', async ({ open, qa }) => {
  qa.sql("UPDATE events SET cover_file_id = (SELECT id FROM files WHERE kind = 'event_photo' LIMIT 1)");
  const { page } = await open('Ali');
  const poster = page.locator('.heroes .slot').first().locator('.top img');
  await expect(poster).toHaveClass(/loaded/);
  await page.waitForTimeout(600);
  // the flight's first pose, read as the copy lands in the page
  const seen = await poster.evaluate((el) => new Promise<{ poster: string; frost: string; start: number[]; shown: number[] }>((done) => {
    const img = el as HTMLImageElement, card = img.closest('.hc')!, frost = card.querySelector<HTMLElement>('.frost img')!;
    const r = img.getBoundingClientRect(), fit = Math.min(r.width / img.naturalWidth, r.height / img.naturalHeight), w = img.naturalWidth * fit, h = img.naturalHeight * fit;
    new MutationObserver(() => {
      const copy = document.querySelector<HTMLElement>('body > .hero');
      if (!copy) return;
      const from = (copy.getAnimations()[0].effect as KeyframeEffect).getKeyframes()[0];
      const n = (v: unknown) => (String(v).match(/-?[\d.]+(e-?\d+)?/g) ?? []).map(Number);
      const [x, y, k] = n(from.transform), clip = n(from.clipPath);
      const [t, rt = t, b = t, l = rt] = clip.slice(0, String(from.clipPath).split('round')[0].match(/-?[\d.]+(e-?\d+)?/g)!.length);
      const W = parseFloat(copy.style.width), H = parseFloat(copy.style.height);
      done({ poster: img.style.visibility, frost: frost.style.visibility,
        start: [parseFloat(copy.style.left) + x + k * l, parseFloat(copy.style.top) + y + k * t, k * (W - l - rt), k * (H - t - b)],
        shown: [r.left + (r.width - w) / 2, r.top + (r.height - h) / 2, w, h] });
    }).observe(document.body, { childList: true });
    card.querySelector<HTMLElement>('.hit')!.click();
  }));
  expect(seen.poster).toBe('hidden');
  expect(seen.frost).toBe('');
  seen.start.forEach((v, i) => expect(Math.abs(v - seen.shown[i]), `${seen.start} from ${seen.shown}`).toBeLessThan(1.5));
});

test('a tap on the tab bar as the ticket leaves is the tab bar\'s', async ({ open, qa }) => {
  qa.sql("UPDATE registrations SET ticket_code = '2-AB23' WHERE event_id = 2 AND user_id = 2"); // made up
  const { page } = await open('Ali');
  const tab = page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.profile')}`) });
  await expect(tab).toBeVisible();
  const at = (await tab.boundingBox())!;
  await page.evaluate(() => { dispatchEvent(new CustomEvent('kb:open', { detail: 'tk_2' })); });
  const pass = page.getByRole('group', { name: s('event.ticket') });
  await expect(pass).toBeVisible();
  await page.waitForTimeout(700);
  // Back, and the leaving held in its first frame, the bar in its place
  await pass.evaluate(async (el) => {
    (window as unknown as { Telegram: { WebView: { receiveEvent: (e: string) => void } } }).Telegram.WebView.receiveEvent('back_button_pressed');
    await new Promise((r) => requestAnimationFrame(r));
    for (const a of document.getAnimations()) if ((a.effect as KeyframeEffect).target === el.closest('.wrap')) a.pause();
    for (const a of document.querySelector('.dock')!.getAnimations()) a.finish();
  });
  await expect(pass).toBeAttached();
  await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2);
  await expect(tab).toHaveAttribute('aria-current', 'page');
});

test('the tab under a pushed page drifts and dims on its clock', async ({ open }) => {
  const { page, back } = await open('Ali');
  await expect(page.locator('.dock')).toBeVisible();
  await page.evaluate(() => { dispatchEvent(new CustomEvent('kb:open', { detail: 'sponsors' })); }); // Profile, the credits pushed over it
  await expect(page.getByRole('region', { name: s('cr.title') })).toBeVisible();
  const on = page.locator('main > section.tab.on');
  await expect(on).toHaveCSS('transition-property', 'transform, opacity');
  await expect(on).toHaveCSS('opacity', '0.5');
  await back.press();
  await expect(on).toHaveCSS('opacity', '1');
});

test('the full-screen pill takes no tap before it shows', async ({ open }) => {
  const { page } = await open('Ali', { platform: 'tdesktop' });
  const menu = page.locator('header .more'), full = page.locator('header .expand');
  await expect(full).toBeVisible();
  await menu.click();
  await expect(full).toBeHidden();
  await page.waitForTimeout(600);
  expect(await menu.evaluate(async (b) => {
    (b as HTMLElement).click();
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    return getComputedStyle(document.querySelector('header .expand')!).visibility;
  })).toBe('hidden');
  await expect(full).toBeVisible();
});
