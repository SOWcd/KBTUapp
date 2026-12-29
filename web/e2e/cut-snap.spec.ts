// What stood cut, covered or out of reach for somebody: a phone at Android's largest text (Telegram's web view follows it),
// a short phone, the light theme over the dark full-screen views, a search field above the keyboard, the 2023 map's missing
// basement. Each is measured; the pictures are for a person to look at (e2e/results/ux), never compared.
import type { Page, TestInfo } from '@playwright/test';
import { test, expect, mapItem, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const tr = (k: keyof typeof ru) => ru[k] as string;
const take = async (page: Page, info: TestInfo, name: string) => {
  await page.clock.fastForward(5000);
  await page.screenshot({ path: `e2e/results/ux/cut-${name}-${info.project.name}.png`, animations: 'disabled' });
};
/** every size token doubled, as e2e/a11y.spec.ts has it: 200% */
const large = (page: Page) => page.addStyleTag({ content: `:root { --fs-title: 68px; --fs-sec: 44px; --fs-card: 34px; --fs-body: 30px;
  --fs-sub: 26px; --fs-cap: 24px; --fs-micro: 22px; --fs-t1: 56px; --fs-t3: 40px; --fs-row: 34px; --fs-tab: 21px; }` });
const SHORT = { width: 320, height: 568 };

test('a check-in answer taller than the phone scrolls to its top', async ({ page, open }, info) => {
  await page.setViewportSize(SHORT);
  await page.route('**/api/checkin', (r) => r.fulfill({ json: { title: 'The first general meeting of the Debate Club this winter', done: false, left: false, again: false } }));
  await open('Ali', { path: '/?startapp=ci_1_1_0123456789abcdef' });
  await expect(page.getByRole('heading', { name: tr('ci.hWait') })).toBeVisible();
  await large(page);
  await take(page, info, 'checkin');
  const top = await page.locator('.card[role=status]').evaluate((card) => {
    const view = card.parentElement!;
    view.scrollTop = 0;
    return card.getBoundingClientRect().top - view.getBoundingClientRect().top - parseFloat(getComputedStyle(view).paddingTop); // the padding keeps clear of the capsule
  });
  expect(top).toBeGreaterThanOrEqual(-1);
});

test('a ticket at large text: its stamp and its button whole, dark glass in both themes', async ({ page, open, qa }, info) => {
  await page.setViewportSize(SHORT);
  qa.sql("UPDATE registrations SET ticket_code = '2-AB23', checked_in_at = 1795582000 WHERE event_id = 2 AND user_id = 2; UPDATE users SET can_dm = 0 WHERE id = 2");
  await open('Ali', { path: '/?startapp=tk_2' });
  const stamp = page.locator('.stamp');
  await expect(stamp).toBeVisible();
  await large(page);
  await stamp.scrollIntoViewIfNeeded();
  await take(page, info, 'ticket');
  const [s, stub] = [(await stamp.boundingBox())!, (await page.locator('.stub').boundingBox())!];
  expect.soft(s.x).toBeGreaterThanOrEqual(stub.x);
  expect.soft(s.x + s.width).toBeLessThanOrEqual(stub.x + stub.width);
  const dm = page.getByRole('button', { name: tr('tk.dmOn'), exact: true });
  await dm.scrollIntoViewIfNeeded();
  await take(page, info, 'ticket-button');
  expect.soft(await dm.evaluate((b) => { const r = document.createRange(); r.selectNodeContents(b); return Math.round(r.getBoundingClientRect().height - b.getBoundingClientRect().height); })).toBeLessThanOrEqual(0);
  expect(await page.getByRole('dialog', { name: tr('event.ticket') }).evaluate((el) => getComputedStyle(el).colorScheme)).toBe('dark');
});

test("the app's menu at large text on a short phone: every name whole, every place in reach", async ({ page, open }, info) => {
  await page.setViewportSize(SHORT);
  await settled(await open('Ali'));
  await large(page);
  await page.getByRole('button', { name: tr('web.menu'), exact: true }).click();
  const panel = page.locator('.panel[role=menu]');
  await expect(panel.getByRole('menuitem', { name: tr('page.news') })).toBeVisible();
  await take(page, info, 'app-menu');
  expect.soft(await panel.locator('.lb').evaluateAll((all) => all.filter((l) => l.scrollWidth > l.clientWidth).map((l) => l.textContent))).toEqual([]);
  for (const item of await panel.getByRole('menuitem').all()) {
    await item.scrollIntoViewIfNeeded();
    await expect.soft(item).toBeInViewport({ ratio: 0.99 });
  }
});

test("the map's menu and keypad at large text: names and the hint whole", async ({ page, open }, info) => {
  const p = await settled(await open('Ali'));
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  await (await mapItem(page, tr('map.open'))).click();
  await expect(page.getByRole('group', { name: tr('map.floors') })).toBeVisible();
  await large(page);
  await page.locator('.side + .more').getByRole('button', { name: tr('common.more'), exact: true }).click();
  const menu = page.locator('.menu.choices');
  await expect(menu.getByRole('group', { name: tr('map.versionsTitle'), exact: true })).toBeVisible();
  await take(page, info, 'map-menu');
  const controls = menu.locator('.choice, .option');
  expect.soft(await controls.evaluateAll((all) => all.filter((x) => { const l = x.querySelector('.lb')!; return l.scrollWidth > l.clientWidth || l.getBoundingClientRect().bottom > x.getBoundingClientRect().bottom + 1; }).map((x) => x.textContent!.trim()))).toEqual([]);
  for (const control of await controls.all()) {
    await control.scrollIntoViewIfNeeded();
    await expect.soft(control).toBeInViewport({ ratio: 0.99 });
  }
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: tr('map.find') }).click();
  const hint = page.locator('.hint');
  await expect(hint).toBeVisible();
  await take(page, info, 'map-keypad');
  expect(await hint.evaluate((el) => el.clientHeight - parseFloat(getComputedStyle(el).fontSize) * 1.2)).toBeGreaterThanOrEqual(0);
});

test('the way over the 2023 map: its missing basement is dimmed there too', async ({ page, open }, info) => {
  const p = await settled(await open('Ali'));
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  const type = async (room: string) => { for (const d of room) await page.locator('.pad').getByRole('button', { name: d, exact: true }).click(); };
  await (await mapItem(page, tr('map.open'))).click();
  await expect(page.getByRole('group', { name: tr('map.floors') })).toBeVisible();
  await page.getByRole('button', { name: tr('map.find') }).click();
  await type('247');
  await page.getByRole('button', { name: tr('pad.find'), exact: true }).click();
  await page.getByRole('button', { name: tr('map.routeHere') }).click();
  await type('305');
  await page.getByRole('button', { name: tr('pad.showWays'), exact: true }).click();
  await page.locator('button.row.best').click();
  await page.locator('.side + .more').getByRole('button', { name: tr('common.more'), exact: true }).click();
  await page.getByRole('menuitemradio', { name: tr('map.ver.old'), exact: true }).click();
  await expect(page.locator('.panel.paper')).toBeVisible();
  const rail = page.locator('.card .rail');
  await expect(rail).toBeVisible();
  await take(page, info, 'map-way');
  await expect(rail.getByRole('button').first()).toHaveAttribute('aria-disabled', 'true');
});
