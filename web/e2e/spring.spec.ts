// The spring builder on the real server (qa.py --spring: ENABLE_SPRING_BUILDER=1, made-up courses and streams): a
// student agrees, names subjects, adds a stream, keeps a main and a spare, finds them again, and makes the main their
// timetable once their own spring has begun; the two 409s on the way. Switched off: no row and no request.
// Two projects only (CI runs chromium-375-dark): the screen's pictures, 320 px included, are in spring-snap.spec.ts.
import type { Page } from '@playwright/test';
import { test, expect, type Qa } from './fixtures';
import ru, { type Key } from '../src/lib/i18n/ru';
import { FIVE, MAIN, SPARE, TITLE, ids, plan, seed, w } from './spring';

const tr = (k: Key) => (ru[k] as string).replace(/­/g, '');
const DEC_2 = 1796187600; // Wednesday 2 Dec 2026, 10:00 in Almaty: the spring term is open, its classes ahead
const JAN_12 = 1799730000; // Tuesday 12 Jan 2027, 10:00 in Almaty: everyone's spring has begun
const pane = (page: Page) => page.getByRole('region', { name: w('cap'), exact: true });
const sheet = (page: Page, name: string) => page.getByRole('dialog', { name, exact: true });
const tiles = (page: Page) => page.locator('.tile');
test.beforeEach(({}, info) => { // eslint-disable-line no-empty-pattern
  test.skip(!['chromium-375-dark', 'webkit-375-dark'].includes(info.project.name), 'the phone-size flow projects CI runs carry it');
});
async function week(page: Page) {
  await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await page.getByRole('button', { name: tr('set.schedule'), exact: true }).click();
  return sheet(page, tr('sched.weekTitle'));
}
const builder = async (page: Page, qa: Qa, ids = '') => { await page.goto(qa.link('Ali', { path: `/?startapp=sp${ids ? `_${ids}` : ''}` })); await expect(pane(page)).toBeVisible(); };

test.describe('switched off', () => {
  test('no row in my timetable, no request', async ({ page, open, qa }) => {
    const asked: string[] = [];
    page.on('request', (r) => { if (new URL(r.url()).pathname.startsWith('/api/spring')) asked.push(r.url()); });
    await open('Ali');
    const sh = await week(page);
    await expect(sh.getByRole('button', { name: tr('sched.update'), exact: true })).toBeVisible();
    await expect(sh.getByRole('button', { name: w('entry'), exact: true })).toHaveCount(0);
    await page.goto(qa.link('Ali', { path: '/?startapp=sp' }));
    await page.waitForTimeout(1500);
    await expect(pane(page)).toHaveCount(0);
    expect(asked).toEqual([]);
  });
});

test.describe('switched on', () => {
  test.use({ qaArgs: ['--spring', '--now', String(DEC_2)] });

  test('agree, subjects, a new stream, a main and a spare, found again after a reload', async ({ page, open, qa }) => {
    const p = await open('Ali');
    await (await week(page)).getByRole('button', { name: w('entry'), exact: true }).click();
    await expect(pane(page)).toBeVisible();
    await page.getByRole('button', { name: w('cOk'), exact: true }).click();
    await expect(page.getByText(w('empty'))).toBeVisible();
    await page.getByRole('button', { name: w('add'), exact: true }).click();
    const pick = sheet(page, w('capSubjects'));
    for (const code of ['MATH102', 'PHYS102', 'CSCI203'] as const) await pick.getByRole('button', { name: new RegExp(TITLE[code]) }).click();
    await p.back.press();
    await expect(tiles(page).first()).toBeVisible();
    expect((await plan(p)).subjects).toEqual(['MATH102', 'PHYS102', 'CSCI203']);

    // a stream the list lacks, added by hand: everyone sees it now
    await pane(page).getByRole('button', { name: new RegExp(TITLE.MATH102) }).first().click();
    const streams = sheet(page, TITLE.MATH102);
    await streams.getByRole('button', { name: w('addGroup'), exact: true }).click();
    const add = page.getByRole('dialog', { name: TITLE.MATH102 }).last();
    await add.getByLabel(w('label'), { exact: true }).fill('07');
    await add.getByLabel(w('begins'), { exact: true }).fill('1600');
    await add.getByLabel(w('ends'), { exact: true }).fill('17.50');
    await add.getByLabel(w('room'), { exact: true }).fill('305');
    await page.getByRole('button', { name: w('addOk'), exact: true }).click();
    await expect(streams.getByText(w('group', 'ru', { g: '07' }), { exact: true })).toBeVisible();
    const t = (await p.api<{ term: string }>('/api/spring/courses')).term;
    const listed = await p.api<{ options: { group: string; official: boolean }[] }>(`/api/spring/options?term=${t}&code=MATH102`);
    expect(listed.options.find((o) => o.group === '07')?.official).toBe(false);
    await p.back.press();

    // the first week kept as the main, the third as the spare
    await page.getByRole('button', { name: w('keepMain'), exact: true }).click();
    await expect(page.getByText(w('spareHint'))).toBeVisible();
    await tiles(page).nth(2).click();
    await page.getByRole('button', { name: w('keepSpare'), exact: true }).click();
    await expect.poll(async () => { const x = await plan(p); return [x.main.length, x.spare.length]; }).toEqual([3, 3]);
    const saved = await plan(p);

    await builder(page, qa);
    await expect(tiles(page).first()).toBeVisible();
    await expect(page.locator('.head b').getByText(w('main'), { exact: true })).toBeVisible();
    await expect(tiles(page).nth(1).getByText(w('spare'), { exact: true })).toBeVisible();
    expect(await plan(p)).toMatchObject({ main: saved.main, spare: saved.spare });
  });

  test('409 plan_revision: another device saved first; both changes are kept', async ({ page, open, qa }) => {
    const p = await open('Ali');
    await seed(p, FIVE.slice(0, 3));
    await builder(page, qa);
    await expect(tiles(page).first()).toBeVisible();
    await seed(p, [...FIVE.slice(0, 3), 'HIST101']); // the other phone
    p.allow(/\/api\/spring\/plan\?term=\S+ 409$/); p.allow(/status of 409 \(Conflict\)$/);
    await page.getByRole('button', { name: w('keepMain'), exact: true }).click();
    await expect(page.getByText(w('merged'))).toBeVisible();
    await expect.poll(async () => (await plan(p)).main.length).toBe(4);
    expect((await plan(p)).subjects).toEqual([...FIVE.slice(0, 3), 'HIST101']);
  });

  test('before my own first day the main cannot replace my timetable yet', async ({ page, open, qa }) => {
    const p = await open('Ali');
    await seed(p, FIVE, MAIN, SPARE);
    await builder(page, qa);
    await expect(pane(page).getByText(new RegExp(`^${w('from').split('{date}')[0]}`))).toBeVisible();
    await expect(page.getByRole('button', { name: w('apply'), exact: true })).toHaveCount(0);
  });
});

test.describe('my own spring has begun', () => {
  test.use({ qaArgs: ['--spring', '--now', String(JAN_12)] });

  test('apply asks first, asks again when my week changed (409 replace_week), then the main is my timetable', async ({ page, open, qa }) => {
    const p = await open('Ali');
    await seed(p, FIVE, MAIN, SPARE);
    await builder(page, qa);
    await page.getByRole('button', { name: w('apply'), exact: true }).click();
    await expect(page.getByText(w('applyAsk'), { exact: true })).toBeVisible();
    // the week changes while the question is open: the bot read a new page
    qa.sql("INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, code, kind, room, term) VALUES (2, 6, '08:00', '08:50', 'Extra', 'EXTRA1', 'lecture', '101', '2027-spring')");
    p.allow(/\/api\/spring\/apply\?term=\S+ 409$/); p.allow(/status of 409 \(Conflict\)$/);
    const refused = page.waitForResponse((r) => r.url().includes('/api/spring/apply') && r.status() === 409);
    await page.getByRole('button', { name: w('applyOk'), exact: true }).click();
    await refused;
    // the first sheet may still be closing: the newest one is last
    await expect(page.getByText(w('applyAsk'), { exact: true }).last()).toBeVisible(); // asked again, never a silent retry
    await page.getByRole('button', { name: w('applyOk'), exact: true }).last().click();
    await expect(page.getByText(w('applied'), { exact: true }).first()).toBeVisible();
    const mine = JSON.stringify(await p.api('/api/me/schedule'));
    expect(mine).toContain(TITLE.MATH102);
    expect(mine).not.toContain('EXTRA1');
  });
});

test.describe('a friend\'s link', () => {
  test.use({ qaArgs: ['--spring', '--now', String(DEC_2)] });

  test('carries only stream ids; the friend sees the week without a name and starts from its subjects', async ({ page, open, qa }) => {
    const p = await open('Ali');
    const arg = (await ids(p, MAIN)).map((x) => x.toString(36)).join('-');
    expect(`sp_${arg}`.length).toBeLessThanOrEqual(64);
    await builder(page, qa, arg);
    await expect(page.getByText(w('friendWeek'), { exact: true }).first()).toBeVisible();
    await expect(pane(page).getByText('Ali')).toHaveCount(0);
    await page.getByRole('button', { name: w('start'), exact: true }).click();
    await page.getByRole('button', { name: w('cOk'), exact: true }).click();
    await expect.poll(async () => (await plan(p)).subjects).toEqual(FIVE);
  });
});
