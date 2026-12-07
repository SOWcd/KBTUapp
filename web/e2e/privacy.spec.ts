// Settings -> Privacy: every optional consent turned on, then off, through the real screen, and after each off the data
// it covered is gone, as the privacy policy promises: the switch reads off after a relaunch, the server no longer returns
// the data, and the consent itself is recorded as withdrawn in the database (read the way each module keeps it).
import { test, expect, type Phone, type Qa, reload } from './fixtures';
import type { Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import ru, { type Key } from '../src/lib/i18n/ru';

const tr = (k: Key) => (ru[k] as string).replace(/­/g, ''); // soft hyphens aren't in the accessible names
const SERVER = resolve(import.meta.dirname, '../../server');
const PYTHON = process.env.QA_PYTHON || (existsSync(join(SERVER, '.venv/bin/python')) ? join(SERVER, '.venv/bin/python') : 'python3');
// cw('clearDate') (lib/i18n/cv.ts, which needs the app's runes to load): the picker's "clear date" in Russian
const CLEAR_DATE = '\u0423\u0431\u0440\u0430\u0442\u044c \u0434\u0430\u0442\u0443';
const ALI = 2, BOTA = 3; // qa.py's made-up people: Ali and Bota aren't friends, Dana is a friend of both

test.use({ qaArgs: ['--reports'] }); // clubs' event reports on, so their switch is there

/** run Python against the server's database (and its modules) and read what it prints as JSON */
function py<T>(qa: Qa, code: string): T {
  const out = execFileSync(PYTHON, ['-c', `import json, sys\nfrom kbtu import db\ncon = db.connect(sys.argv[1])\n${code}`, qa.db], { cwd: SERVER, encoding: 'utf8' });
  return JSON.parse(out) as T;
}
const query = <T = Record<string, unknown>>(qa: Qa, sql: string) =>
  py<T[]>(qa, `print(json.dumps([dict(r) for r in con.execute(${JSON.stringify(sql)})]))`);

const nav = (page: Page) => page.getByRole('navigation', { name: tr('nav.label') });

/** Profile -> Settings -> one of its pages (Privacy, About me) */
async function settingsPage(p: Phone, k: Key) {
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await p.page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  const list = p.page.getByRole('region', { name: tr('me.settings'), exact: true });
  await list.getByRole('button', { name: new RegExp(`^${tr(k)}`) }).click(); // About me's name has my name after it
  const page = p.page.getByRole('region', { name: tr(k), exact: true });
  await expect(page).toBeVisible();
  return page;
}

/** the app opened afresh, then back on the same settings page */
async function relaunch(p: Phone, k: Key) {
  await reload(p.page);
  await expect(nav(p.page)).toBeVisible();
  return settingsPage(p, k);
}

/** a tap on a switch, where a finger lands: its label (Row's 44-px hit area over the input) */
const flip = (sw: ReturnType<Page['getByRole']>) => sw.locator('xpath=..').click();

const ask = (page: Page, k: Key) => page.getByRole('alertdialog', { name: tr(k), exact: true });

test('turning off "suggest me" takes me out of People you may know, both ways', async ({ open, qa }) => {
  qa.sql(`INSERT INTO pymk_consents (user_id, version, at) VALUES (${BOTA}, 'pymk2', strftime('%s'));`); // Bota is in already
  const ali = await open('Ali');
  let privacy = await settingsPage(ali, 'set.privacy');
  const sw = () => privacy.getByRole('switch', { name: tr('set.suggestMe'), exact: true });
  await expect(sw()).not.toBeChecked();

  // on: its words first, then my yes
  await flip(sw());
  await ask(ali.page, 'pymk.askTitle').getByRole('button', { name: tr('pymk.on'), exact: true }).click();
  await expect(sw()).toBeChecked();
  await expect.poll(async () => (await ali.api<{ settings: { suggestMe: boolean } }>('/api/me')).settings.suggestMe).toBe(true);
  const suggested = async (p: Phone) => (await p.api<{ suggest: { person: { id: number } }[] | null }>('/api/friends')).suggest;
  expect((await suggested(ali))?.map((s) => s.person.id)).toContain(BOTA); // Dana is our mutual friend
  qa.sql(`INSERT INTO pymk (user_id, other_id, clubs, score) VALUES (${BOTA}, ${ALI}, 0, 2);`); // the night's list: Bota is offered Ali
  const bota = await open('Bota');
  expect((await suggested(bota))?.map((s) => s.person.id)).toContain(ALI);
  await ali.look('suggest me on');

  // off: no question, gone both ways at once
  await flip(sw());
  await expect(sw()).not.toBeChecked();
  await expect.poll(async () => (await ali.api<{ settings: { suggestMe: boolean } }>('/api/me')).settings.suggestMe).toBe(false);
  privacy = await relaunch(ali, 'set.privacy');
  await expect(sw()).not.toBeChecked();
  await ali.look('suggest me off after a relaunch');
  expect(await suggested(ali)).toBeNull(); // the page offers the switch again, nothing to see
  expect((await suggested(bota))?.map((s) => s.person.id) ?? []).not.toContain(ALI);
  expect(query(qa, `SELECT user_id FROM pymk_consents WHERE user_id = ${ALI}`)).toEqual([]);
  expect(query(qa, `SELECT user_id FROM pymk WHERE user_id = ${ALI} OR other_id = ${ALI}`)).toEqual([]);
});

test('turning off my name in "Made together" hides it from the list', async ({ open, qa }) => {
  // a line of Ali's that shipped: the screen has something of his to name him for
  qa.sql(`INSERT INTO credits (tg_id, kind, ru, kk, en, shipped_on, created_at) VALUES (1002, 'find', 'Found a bug', 'Found a bug', 'Found a bug', '2026-11-01', strftime('%s'));`);
  const ali = await open('Ali');
  let privacy = await settingsPage(ali, 'set.privacy');
  const sw = () => privacy.getByRole('switch', { name: tr('cr.setRow'), exact: true });
  await expect(sw()).not.toBeChecked();
  type Credits = { people: { person: { id: number } | null }[]; mine: { consent: boolean | null } | null };
  const named = async () => (await ali.api<Credits>('/api/credits')).people.some((p) => p.person?.id === ALI);
  expect(await named()).toBe(false); // nameless until his yes

  // on: the sheet shows what everyone would see, and the switch turns on once the yes is kept
  await flip(sw());
  await ali.page.getByRole('dialog', { name: tr('cr.title'), exact: true }).getByRole('button', { name: tr('cr.show'), exact: true }).click();
  await expect(sw()).toBeChecked();
  expect(await named()).toBe(true);
  await ali.look('made together on');

  // off: at once
  await flip(sw());
  await expect(sw()).not.toBeChecked();
  await expect.poll(async () => (await ali.api<Credits>('/api/credits')).mine?.consent).toBe(false);
  privacy = await relaunch(ali, 'set.privacy');
  await expect(sw()).not.toBeChecked();
  await ali.look('made together off after a relaunch');
  expect(await named()).toBe(false);
  // every answer is a row, never replaced: the latest says hide
  const answers = query<{ show: number; version: string }>(qa, `SELECT show, version FROM credit_consents WHERE user_id = ${ALI} ORDER BY id`);
  expect(answers).toEqual([{ show: 1, version: 'cr3' }, { show: 0, version: 'cr3' }]);
});

test('withdrawing my consent to club event reports erases my marks in them', async ({ open, qa }) => {
  const ali = await open('Ali');
  let privacy = await settingsPage(ali, 'set.privacy');
  const sw = () => privacy.getByRole('switch', { name: tr('evr.mine'), exact: true });
  await expect(sw()).not.toBeChecked();

  // on: the clause first, then my yes
  await flip(sw());
  await ask(ali.page, 'evr.consentT').getByRole('button', { name: tr('evr.consentOk'), exact: true }).click();
  await expect(sw()).toBeChecked();
  expect(query(qa, `SELECT version FROM report_consents WHERE user_id = ${ALI}`)).toEqual([{ version: 'evr2' }]);
  // the club marks him at its event (Studio's report), and he sees it in his own log
  qa.sql(`INSERT INTO club_reports (event_id, org_id, filled_by, filled_at, edited_by, edited_at)
            SELECT id, 1, 1, strftime('%s'), 1, strftime('%s') FROM events WHERE org_id = 1 ORDER BY id LIMIT 1;
          INSERT INTO club_report_marks (event_id, org_id, user_id, status, comment, comment_by, comment_at)
            SELECT event_id, 1, ${ALI}, 'present', 'On time', 1, strftime('%s') FROM club_reports;`);
  type Me = { reports: { consent: boolean }; reportLog?: unknown[] };
  expect((await ali.api<Me>('/api/me?reportLog=true')).reportLog).toHaveLength(1);
  await ali.look('event reports on');

  // off: asked once more, then withdrawn
  await flip(sw());
  await ask(ali.page, 'evr.offT').getByRole('button', { name: tr('evr.offOk'), exact: true }).click();
  await expect(sw()).not.toBeChecked();
  privacy = await relaunch(ali, 'set.privacy');
  await expect(sw()).not.toBeChecked();
  await ali.look('event reports off after a relaunch');
  const me = await ali.api<Me>('/api/me?reportLog=true');
  expect(me.reports).toEqual({ consent: false });
  expect(me.reportLog).toEqual([]);
  expect(query(qa, `SELECT user_id FROM report_consents WHERE user_id = ${ALI}`)).toEqual([]);
  expect(query(qa, `SELECT user_id FROM club_report_marks WHERE user_id = ${ALI}`)).toEqual([]);
});

test('turning off "the creator may see my name" deletes my phone and takes me off his list', async ({ open, qa }) => {
  // on as Telegram's phone dialog would leave it (it can't run in a test): a yes with a made-up phone
  qa.sql(`INSERT INTO name_share (user_id, version, shared, phone, at) VALUES (${ALI}, 'ns1', 1, '+77000000000', strftime('%s'));`);
  const listed = () => py<number[]>(qa, 'from kbtu.logic import nameshare\nprint(json.dumps([r[0] for r in nameshare.listing(con)]))');
  expect(listed()).toEqual([1002]);
  const ali = await open('Ali');
  let privacy = await settingsPage(ali, 'set.privacy');
  const sw = () => privacy.getByRole('switch', { name: tr('ns.row'), exact: true });
  await expect(sw()).toBeChecked();
  await ali.look('name for the creator on');

  await flip(sw());
  await expect(sw()).not.toBeChecked();
  privacy = await relaunch(ali, 'set.privacy');
  await expect(sw()).not.toBeChecked();
  await ali.look('name for the creator off after a relaunch');
  expect((await ali.api<{ nameShare: unknown }>('/api/me')).nameShare).toEqual({ on: false, phone: false });
  // the no is kept (never asked again), without the phone
  expect(query(qa, `SELECT shared, phone, version FROM name_share WHERE user_id = ${ALI}`)).toEqual([{ shared: 0, phone: null, version: 'ns1' }]);
  expect(listed()).toEqual([]);
});

test('clearing my birthday removes the date and stops telling my friends', async ({ open, qa }) => {
  const ali = await open('Ali');
  let about = await settingsPage(ali, 'set.aboutMe');
  const row = () => about.getByRole('button', { name: new RegExp(`^${tr('birthday.date')}`) });
  const notify = () => about.getByRole('switch', { name: tr('birthday.notify'), exact: true });
  await expect(row()).toContainText(tr('look.noNick'));
  await expect(notify()).toHaveCount(0);

  // on: a date (the picker starts at 18 years ago), then the friends' notice
  await row().click();
  const picker = ali.page.getByRole('dialog', { name: tr('birthday.date'), exact: true });
  await picker.getByRole('button', { name: tr('birthday.save'), exact: true }).click();
  await expect(picker).toBeHidden();
  await expect(row()).not.toContainText(tr('look.noNick'));
  await flip(notify());
  await expect(notify()).toBeChecked();
  type Me = { birthDate: string | null; birthdayNotify: boolean };
  await expect.poll(async () => (await ali.api<Me>('/api/me')).birthdayNotify).toBe(true);
  expect((await ali.api<Me>('/api/me')).birthDate).toMatch(/^\d{4}-\d\d-\d\d$/);
  await ali.look('birthday on');

  // off: the date cleared, and the notice goes with it
  await row().click();
  await picker.getByRole('button', { name: CLEAR_DATE, exact: true }).click();
  await expect(picker).toBeHidden();
  await expect(row()).toContainText(tr('look.noNick'));
  await expect(notify()).toHaveCount(0);
  about = await relaunch(ali, 'set.aboutMe');
  await expect(row()).toContainText(tr('look.noNick'));
  await expect(notify()).toHaveCount(0);
  await ali.look('birthday cleared after a relaunch');
  const me = await ali.api<Me>('/api/me');
  expect([me.birthDate, me.birthdayNotify]).toEqual([null, false]);
  expect(query(qa, `SELECT birth_date, birth_date_consent_at, birthday_notify FROM users WHERE id = ${ALI}`))
    .toEqual([{ birth_date: null, birth_date_consent_at: null, birthday_notify: 0 }]);
});
