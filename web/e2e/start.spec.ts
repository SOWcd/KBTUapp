import { readFileSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, reload } from './fixtures';
import ru from '../src/lib/i18n/ru';

const tab = (page: Page, name: string) => page.getByRole('navigation', { name: ru['nav.label'] })
  .getByRole('button', { name: new RegExp(`^${name}`) });

test('Today is present in the same frame as the default agenda', async ({ open, page }) => {
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  // With the old dynamic import, force the first agenda to mount before Today can arrive.
  await page.route(/\/assets\/Today26-[\w-]+\.js$/, async (route) => { await held; await route.continue(); });
  try {
    await open('Ali', { platform: 'ios' });
    await expect(page.locator('.tab.home .agenda')).toBeVisible();
    await expect(page.locator('.tab.home .t26')).toBeAttached();
  } finally { release(); }
});

test('launch reads followed-club news once after the Afisha', async ({ open, page }) => {
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route((u) => u.pathname === '/api/events', async (route) => { await held; await route.continue(); });
  let subs = 0;
  page.on('request', (r) => {
    const u = new URL(r.url());
    if (u.pathname === '/api/posts' && u.searchParams.get('scope') === 'subs') subs++;
  });
  await page.bringToFront();
  try {
    await open('Ali', { platform: 'ios' });
    await expect(page.locator('#boot')).toHaveCount(0);
    expect(subs).toBe(0);
    const mine = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/friends');
    release();
    await mine;
    await expect.poll(() => subs).toBe(1);
  } finally { release(); }
});

async function waitForCopy(page: Page, field: 'ratings' | 'scheduleReady') {
  await expect.poll(() => page.evaluate((key) => Object.keys(localStorage).some((k) => {
    if (!k.endsWith(':snapshot')) return false;
    const value = JSON.parse(localStorage.getItem(k)!).value;
    return key === 'ratings' ? value.ratings?.some((e: { title: string }) => e.title === 'Karaoke night') : value.scheduleReady === true;
  }), field)).toBe(true);
}

test('the timetable prompt is already on the saved launch with an empty timetable', async ({ open, page, qa }) => {
  qa.sql('DELETE FROM schedule_classes WHERE user_id = 2');
  await open('Ali', { platform: 'ios' });
  const prompt = page.getByText(ru['sched.cardTitle'], { exact: true });
  await expect(prompt).toBeVisible();
  await waitForCopy(page, 'scheduleReady');
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route('**/api/me/schedule', async (route) => { await held; await route.continue(); });
  try {
    await reload(page);
    await expect(prompt).toBeVisible();
  } finally { release(); }
});

test('the rating prompt is already on the saved launch while both past lists are held', async ({ open, page }) => {
  await open('Ali', { platform: 'ios' });
  const prompt = page.locator('.tab.home .rate').getByText('Karaoke night', { exact: true });
  await expect(prompt).toBeVisible();
  await waitForCopy(page, 'ratings');
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route((u) => u.pathname === '/api/events/past', async (route) => { await held; await route.continue(); });
  try {
    await reload(page);
    await expect(prompt).toBeVisible();
  } finally { release(); }
});

test('a long profile name refits when its column gets narrower', async ({ open, page, qa }) => {
  qa.sql("UPDATE students SET first_name = 'Alexandria', last_name = 'Montgomery' WHERE user_id = 2");
  const viewport = page.viewportSize()!;
  await page.setViewportSize({ ...viewport, width: 480 });
  await open('Ali', { platform: 'ios' });
  await tab(page, ru['tab.profile']).click();
  const name = page.locator('.tab.on .nm');
  await expect(name).toContainText('Alexandria');
  const px = () => name.evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
  const wide = await px();
  await page.setViewportSize({ ...viewport, width: 375 });
  await expect.poll(px).toBeLessThan(wide);
  expect(await px()).toBeGreaterThanOrEqual(16);
});

test('posting in a new Gallery month keeps the existing thumbnail nodes', async ({ open, page, qa }) => {
  qa.sql(`UPDATE files SET created_at = 1704067200 WHERE kind = 'event_photo';
    UPDATE gallery_photos SET created_at = 1704067200;
    INSERT INTO gallery_consents (user_id, version, allowed, at) VALUES (2, 'place1', 0, 1704067200);`);
  await open('Ali', { platform: 'ios' });
  await page.getByRole('button', { name: ru['gallery.title'], exact: true }).first().click();
  const wall = page.getByRole('region', { name: ru['gallery.title'], exact: true }).locator('.sq.wall');
  const older = wall.locator('img').first();
  await expect(older).toBeAttached();
  await expect(wall).toHaveCount(1);
  const thumbnail = (await older.elementHandle())!;
  await expect(page.getByRole('button', { name: ru['album.addMine'], exact: true })).toBeVisible();
  await page.locator('input[type=file][multiple]').setInputFiles({ name: 'example.png', mimeType: 'image/png',
    buffer: readFileSync(new URL('../public/icon-512.png', import.meta.url)) });
  await expect(wall).toHaveCount(2);
  await expect(wall.first().locator('.c.mine:not(.wait)')).toBeAttached();
  expect(await thumbnail.evaluate((el) => el.isConnected)).toBe(true);
});
