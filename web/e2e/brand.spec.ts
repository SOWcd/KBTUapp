// A client's build: the app built with BRAND=unorta (web/brands/unorta) on a server with every KBTU-only area switched
// off (ENABLE_*=0, which qa.py hands to its server). The name and the mark are the brand's, the areas' tabs and rows are
// gone, and each screen is saved as a picture for a person to look at (e2e/results/brand, the workflow's artifact):
// nothing is compared. Only .github/workflows/brand.yml runs it: KBTU's own build is every other spec's.
import { mkdirSync } from 'node:fs';
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import sru from '../src/lib/i18n/staff.ru';

const OUT = 'e2e/results/brand';
const tr = (k: keyof typeof ru) => ru[k] as string;

async function shot(p: Phone, name: string) {
  await p.look(name);
  await p.page.clock.fastForward(5000); // the capsule and the toasts at rest
  mkdirSync(OUT, { recursive: true });
  await p.page.screenshot({ path: `${OUT}/${name}-${test.info().project.metadata.theme}.png`, animations: 'disabled' });
}

test('the brand and the areas switched off', async ({ open }) => {
  const p = await settled(await open('Ali')), page = p.page;
  // a phone's very first launch asks for the week beside /api/me, before it knows the timetable is off: refused once
  // (the next launches know from the kept copy and never ask)
  p.allow(/\/api\/me\/schedule/); p.allow(/status of 404 \(Not Found\)$/);
  const nav = page.locator('nav.nav');
  await expect(page).toHaveTitle('Unorta');
  // Events, Clubs, Profile: no Forum, and no corner button (neither the assistant nor the map)
  await expect(nav.getByRole('button')).toHaveCount(3);
  await expect(page.locator('.dock .mapb')).toHaveCount(0);
  expect(await page.getByText(/KBTU App/).evaluateAll((all) => all.map((e) => e.outerHTML.slice(0, 200))), 'the old name on the screen').toEqual([]);
  // the accent is the brand's, over the tokens
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--accent').trim().toUpperCase())).toBe('#0A8580');
  await shot(p, 'afisha');

  await page.getByRole('button', { name: 'Board games night', exact: true }).first().click();
  await expect(page.getByRole('dialog').first()).toBeVisible();
  await shot(p, 'event');
  await p.back.press();

  await nav.getByRole('button', { name: tr('page.clubs'), exact: true }).click();
  await expect(page.getByRole('heading', { name: new RegExp(`^${tr('clubs.allClubs')}`) })).toBeVisible();
  await shot(p, 'clubs');

  await nav.getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await expect(page.getByRole('button', { name: tr('me.settings'), exact: true })).toBeVisible();
  await expect(page.getByText(tr('set.schedule'), { exact: true })).toHaveCount(0); // no timetable here: no row for it
  await shot(p, 'profile');

  await page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  const list = page.getByRole('region', { name: tr('me.settings') });
  await expect(list).toBeVisible();
  await shot(p, 'settings');
});

test('a member confirms against the organiser\'s list', async ({ open }) => {
  // Dana, the deployment's admin, uploads the list from a file
  const d = await settled(await open('Dana'));
  d.allow(/\/api\/me\/schedule/); d.allow(/status of 404 \(Not Found\)$/);
  await d.page.locator('nav.nav').getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await d.page.getByRole('button', { name: tr('me.admin'), exact: true }).click();
  await d.page.getByText(sru['adm.memberList'], { exact: true }).click();
  await expect(d.page.getByText(sru['adm.memberList.hint'])).toBeVisible();
  await shot(d, 'members-admin');
  await d.page.locator('input[type=file]').setInputFiles({ name: 'members.csv', mimeType: 'text/csv',
    buffer: Buffer.from('Name;ID;E-mail\nAskarova Bota;U-1003;bota@uni.example\nTestov Timur;U-1004;timur@uni.example\nTestova Aina;U-1005;aina@uni.example;+7 700 000 00 00\n') });
  await expect(d.page.getByText('Askarova Bota')).toBeVisible();
  await shot(d, 'members-file');
  await d.page.getByRole('button', { name: sru['adm.memberList.load'], exact: true }).click();
  await expect(d.page.getByText(sru['adm.memberList.added'])).toBeVisible();
  await shot(d, 'members-loaded');

  // Bota, not confirmed yet: the guest card's button opens the e-mail step, then the code step
  const b = await settled(await open('Bota')), page = b.page;
  b.allow(/\/api\/me\/schedule/); b.allow(/status of 404 \(Not Found\)$/);
  await page.locator('nav.nav').getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await page.locator('section.lone').getByRole('button').click(); // the guest card's one button
  await expect(page.getByText(sru['member.big'])).toBeVisible();
  await shot(b, 'member-email');
  await page.getByLabel(sru['member.email']).fill('bota@uni.example');
  await page.getByRole('button', { name: sru['member.send'], exact: true }).click();
  await expect(page.getByRole('button', { name: sru['member.confirm'], exact: true })).toBeVisible();
  await shot(b, 'member-code');
  b.allow(/\/api\/members\/confirm/); b.allow(/status of 400 \(Bad Request\)$/);
  await page.getByLabel(sru['member.code']).fill('000000'); // the sixth digit sends it; a made-up code is refused
  await expect(page.getByText(sru['member.badCode'])).toBeVisible();
  await shot(b, 'member-wrong');
});

test('the entrance outside Telegram', async ({ page, qa }, info) => {
  await page.goto(qa.url);
  await expect(page.getByRole('heading', { name: tr('web.hello') })).toBeVisible();
  await expect(page).toHaveTitle('Unorta');
  await expect(page.getByText(/KBTU/)).toHaveCount(0);
  await page.waitForTimeout(1500); // the entrance's own arrival
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: `${OUT}/entrance-${info.project.metadata.theme}.png`, animations: 'disabled' });
});
