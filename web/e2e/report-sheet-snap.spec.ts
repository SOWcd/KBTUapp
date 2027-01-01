// The report window (screens/sheets/ReportSheet.svelte) from each place that opens it: a profile, an event, a forum
// post, a photo (a reason, a few words if they like, Send) and the ones with nothing to pick, a forum comment and a pen
// pal chat. One tap on a reason and one on Send is the longest way; the picked reason is the group's checked radio. Each as it opens, with a reason picked, and with words typed over the keyboard, at 375 and 320 px, in both
// themes: pictures for a person to look at (e2e/results/ux, CI's artifact `ux-*`: never compared, never committed).
// No browser here has an on-screen keyboard: one is simulated the way a phone reports it (e2e/keyboard.spec.ts).
import { mkdirSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, settled, type Phone, type Qa } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/ux/report-sheet';
const tr = (k: keyof typeof ru) => ru[k] as string;
const KB = 300;
const AT = 1797525000; // Dec 17, 21:30 Almaty: the pen pal's evening
type Kb = { __kb: (px: number) => void };

async function keyboard(page: Page) {
  await page.addInitScript(() => {
    const real = window.visualViewport!, ev = new EventTarget(), w = window as unknown as { __kb: (px: number) => void };
    let kb = 0;
    const fake = {
      get width() { return real.width; }, get height() { return innerHeight - kb; }, offsetTop: 0, offsetLeft: 0,
      get pageTop() { return scrollY; }, pageLeft: 0, scale: 1,
      addEventListener: ev.addEventListener.bind(ev), removeEventListener: ev.removeEventListener.bind(ev),
    };
    Object.defineProperty(window, 'visualViewport', { get: () => fake, configurable: true });
    w.__kb = (px) => { kb = px; ev.dispatchEvent(new Event('resize')); };
  });
}

/** Ali with his achievements seen and the install hint off: nothing of the app's own comes up over the pictures */
async function quiet(page: Page, qa: Qa) {
  const init = new URLSearchParams(qa.link('Ali').split('#')[1]).get('tgWebAppData')!;
  const call = (path: string, body?: unknown) => page.request.fetch(`${qa.url}/api${path}`, {
    method: body ? 'POST' : 'GET', headers: { Authorization: `tma ${init}`, 'Content-Type': 'application/json' }, data: body ? JSON.stringify(body) : undefined });
  const me = await (await call('/me?reportLog=false')).json() as { unlocked: { code: string; level: number }[] };
  for (const u of me.unlocked) await call('/me/unlocked', u);
  await page.addInitScript(() => { try { localStorage.setItem('kb-install', '1'); } catch { /* storage blocked */ } });
}

const window_ = (page: Page) => page.getByRole('dialog', { name: tr('rep.title'), exact: true });

/** the window's pictures: as it opened; then, where a reason is picked, with one picked and with words over the keyboard */
async function pictures(p: Phone, theme: string, name: string, reasons = true) {
  const page = p.page;
  const shot = async (state: string) => {
    await page.clock.fastForward(3000);
    await page.waitForTimeout(400);
    if (process.env.PW_WS) { mkdirSync(OUT, { recursive: true }); await page.screenshot({ path: `${OUT}/${name}-${state}-${theme}.png`, animations: 'disabled' }); }
  };
  await shot('1-open');
  await p.look(`report ${name}`);
  if (!reasons) return;
  const sheet = window_(page);
  // nothing picked: nothing to send yet. A tap on a reason: it is the checked one of its group, and Send names it
  const send = sheet.getByRole('button', { name: new RegExp(`^${tr('rep.send')}`) });
  await expect(send).toBeDisabled();
  await sheet.getByRole('radio').nth(1).click();
  await expect(sheet.getByRole('radio', { checked: true })).toHaveCount(1);
  await expect(sheet.getByRole('radio').nth(1)).toBeChecked();
  await expect(send).toBeEnabled();
  await expect(send).toHaveAccessibleName(new RegExp(`^${tr('rep.send')}: .+`));
  await shot('2-picked');
  await sheet.locator('textarea').click();
  await page.evaluate((px) => (window as unknown as Kb).__kb(px), KB);
  await sheet.locator('textarea').fill('The same thing for the third time this week.');
  // the whole bar stands over the keyboard, at 320 px too: the words and Send
  const over = async () => expect.poll(async () => { const b = (await send.boundingBox())!; return b.y + b.height <= await page.evaluate(() => window.visualViewport!.height); }, { timeout: 5000 }).toBe(true);
  await over();
  await shot('3-words');
  await page.setViewportSize({ width: 320, height: 568 });
  await over();
  await shot('4-words-320');
}

test('the report window: a profile', async ({ open, page }, info) => {
  await keyboard(page);
  const p = await settled(await open('Ali', { path: '/?startapp=u_3' }));
  const person = page.getByRole('dialog', { name: tr('cap.person') });
  await expect(person.getByRole('heading', { name: tr('person.awards') })).toBeVisible();
  await person.getByRole('button', { name: tr('common.more'), exact: true }).click();
  await page.getByRole('menu').getByRole('menuitem', { name: tr('person.report'), exact: true }).click();
  await expect(window_(page)).toBeVisible();
  await pictures(p, info.project.metadata.theme, 'profile');
  // a reason and Send: it went
  await window_(page).getByRole('button', { name: new RegExp(`^${tr('rep.send')}`) }).click();
  await expect(page.locator('.toast')).toContainText(tr('rep.sent'));
  await expect(window_(page)).toHaveCount(0);
});

test('the report window: an event', async ({ open, page }, info) => {
  await keyboard(page);
  const p = await settled(await open('Ali'));
  await page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  const report = page.getByRole('dialog').filter({ hasText: 'Atrium' }).getByRole('button', { name: tr('cm.report'), exact: true });
  await report.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await report.click();
  await expect(window_(page)).toBeVisible();
  await pictures(p, info.project.metadata.theme, 'event');
});

test('the report window: a forum post and a comment under one', async ({ open, page, qa }, info) => {
  await keyboard(page);
  await quiet(page, qa);
  const p = await open('Ali');
  await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.forum') }).click();
  const row = (text: string) => page.locator('[data-post] article', { hasText: text });
  await expect(row('Who wants to team up for the hackathon')).toBeVisible();
  // a comment first (nothing to pick: it goes as a /report in the group), then the post
  await row('Who wants to team up for the hackathon').locator('.open').click({ position: { x: 200, y: 22 } });
  const thread = page.getByRole('dialog', { name: tr('fct.title'), exact: true });
  await thread.locator('.row', { hasText: 'Is there a team chat already?' }).getByRole('button', { name: tr('common.more'), exact: true }).click();
  await page.getByRole('menu').getByRole('menuitem', { name: tr('cm.report'), exact: true }).click();
  await expect(page.getByRole('button', { name: tr('cm.report'), exact: true }).last()).toBeVisible();
  await pictures(p, info.project.metadata.theme, 'comment', false);
  await p.back.press();
  await p.back.press();
  await expect(thread).toHaveCount(0);
  await row('Is the library open on Sunday').getByRole('button', { name: tr('common.more'), exact: true }).click();
  await page.getByRole('menu').getByRole('menuitem', { name: tr('cm.report'), exact: true }).click();
  await expect(window_(page)).toBeVisible();
  await pictures(p, info.project.metadata.theme, 'post');
});

test('the report window: a photo', async ({ open, page }, info) => {
  await keyboard(page);
  const p = await settled(await open('Ali'));
  await page.getByRole('button', { name: tr('gallery.title'), exact: true }).first().click();
  const home = page.getByRole('region', { name: tr('gallery.title'), exact: true });
  await home.locator('.shelf button').first().click();
  const album = page.getByRole('region', { name: 'Karaoke night', exact: true });
  const photos = album.getByRole('button', { name: new RegExp(`^${tr('fc.photo')} \\d+$`) });
  await expect(photos.first()).toBeVisible();
  // someone else's photo: my own has no Report
  const report = page.locator('.viewer').getByRole('button', { name: tr('cm.report'), exact: true });
  for (let i = 0; i < 6; i++) {
    await photos.nth(i).click();
    await expect(page.locator('.viewer .film')).toBeVisible();
    if (await report.waitFor({ timeout: 2000 }).then(() => true, () => false)) break;
    await p.back.press();
    await expect(page.locator('.viewer')).toHaveCount(0);
  }
  await report.click();
  await expect(window_(page)).toBeVisible();
  await pictures(p, info.project.metadata.theme, 'photo');
});

test.describe('a pen pal', () => {
  test.use({ qaArgs: ['--penpal', '--now', String(AT)] });
  test('the report window: a pen pal chat', async ({ open, page, qa }, info) => {
    qa.sql(`INSERT INTO penpal_people (user_id, consent, consent_at, joins) VALUES (2, 'pp1', ${AT}, 1), (3, 'pp1', ${AT}, 1);
      INSERT INTO penpal_pairs (a, b, a_mask, b_mask, created_at) VALUES (2, 3, 0, 7, ${AT});`);
    const p = await open('Ali');
    await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
    await page.getByRole('button', { name: tr('cap.penpal'), exact: true }).click();
    await page.getByRole('dialog').last().getByRole('button', { name: tr('pp.more'), exact: true }).click();
    await page.getByRole('menu').getByRole('menuitem', { name: tr('cm.report'), exact: true }).click();
    await expect(page.getByText(tr('pp.reportText')).last()).toBeVisible();
    await pictures(p, info.project.metadata.theme, 'penpal', false);
  });
});
