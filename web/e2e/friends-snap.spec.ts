// The Friends sheet as it ships and in its three new looks (lib/ux.ts frLook), for the owner to pick from: at an
// iPhone's 390x844 in both themes (the snap-* projects), Dana's with made-up friends, two requests to answer, one of
// her own waiting and two events friends go to. Saved as review artifacts (e2e/results/ux: looked at, never compared,
// never committed). Each new look also checks what a first-time student must find: the search, a request's Accept and
// a friends' event. Goes with the looks once he picks.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
// made-up students beside qa.py's three: 10-13 Dana's friends (10 goes to the board games, 11 and 12 to the Open Mic),
// 14 and 15 ask her, she asked 16
const PEOPLE = [[10, 'Aruzhan', 'Bekova'], [11, 'Dias', 'Sadykov'], [12, 'Madina', 'Omarova'], [13, 'Temirlan', 'Akhmetov'],
  [14, 'Kamila', 'Serikova'], [15, 'Sanzhar', 'Nurpeisov'], [16, 'Zhansaya', 'Ismailova']] as const;
const at = '(SELECT created_at FROM users WHERE id = 1)';
const SEED = PEOPLE.map(([id, first, last]) => `
  INSERT INTO users (id, tg_id, tg_username, tg_first_name, tg_last_name, lang, can_dm, created_at, seen_at, qr_code, card_no)
    SELECT ${id}, ${1000 + id}, '${first.toLowerCase()}', '${first}', '${last}', 'ru', 1, created_at, seen_at, 'QAQAQAQA${id}', ${id} FROM users WHERE id = 1;
  INSERT INTO students (user_id, student_id, first_name, last_name, email, course, school, consent_version, consent_at, verified_at, synced_at)
    SELECT ${id}, '24B${100000 + id}', '${first}', '${last}', '${first.toLowerCase()}@kbtu.kz', ${1 + id % 4}, school, consent_version, consent_at, verified_at, synced_at FROM students WHERE user_id = 1;`).join('') + `
  INSERT INTO friendships (a, b, created_at) VALUES (1, 10, ${at}), (1, 11, ${at}), (1, 12, ${at}), (1, 13, ${at});
  INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (2, 10, 'going', 'QA-F10', ${at}, ${at}), (1, 11, 'going', 'QA-F11', ${at}, ${at}), (1, 12, 'going', 'QA-F12', ${at}, ${at});
  INSERT INTO friend_requests (from_id, to_id, status, created_at) VALUES (14, 1, 'pending', ${at}), (15, 1, 'pending', ${at}), (1, 16, 'pending', ${at});`;

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) test.describe(`${width}: the Friends sheet, as it ships and its three looks`, () => {
  test.use({ viewport: { width, height }, deviceScaleFactor: 2 });
  for (const [v, name] of [['0', 'before'], ['1', 'v1'], ['2', 'v2'], ['3', 'v3']] as const) test(name, async ({ open, qa }, info) => {
    qa.sql(SEED);
    const p = await settled(await open('Dana', { path: `/?fr=${v}` }));
    const page = p.page, theme = info.project.metadata.theme as string;
    const save = async (step: string) => {
      await page.clock.fastForward(3000);
      await p.look(`${width} friends ${name} ${step}`.trim());
      if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/${[width, name, step, theme].filter(Boolean).join('-')}.png`, animations: 'disabled' });
    };
    await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.profile')}`) }).click(); // its name carries the requests' dot
    await page.getByRole('button', { name: new RegExp(`^${s('page.friends')}`) }).first().click();
    const sheet = page.getByRole('dialog', { name: s('page.friends') });
    await expect(sheet.getByRole('button', { name: s('fr.accept'), exact: true })).toHaveCount(2); // Kamila's and Sanzhar's
    await save('');
    if (v === '0') return;

    const tab = (k: keyof typeof ru) => sheet.getByRole('radio', { name: new RegExp(`^${s(k)}`) });
    if (v === '3') {
      // the requests wait, so their tab is the one open; the other two are a tap away
      await tab('fr.tabPlans').click();
      await expect(sheet.getByRole('button', { name: 'Board games night', exact: true })).toBeVisible();
      await save('plans');
      await tab('page.friends').click();
      await expect(sheet.getByRole('button', { name: /Ali Nurlanov/ })).toBeVisible();
      await save('friends');
    } else {
      await expect(sheet.getByRole('button', { name: 'Board games night', exact: true })).toBeVisible();
      await sheet.getByRole('button', { name: /Ali Nurlanov/ }).first().scrollIntoViewIfNeeded();
      await save('more');
    }
    // the search: my friends by name, and whoever isn't one a tap from the lookup by @username
    await sheet.getByRole('searchbox').fill('mad');
    await expect(sheet.getByRole('button', { name: /Madina Omarova/ })).toBeVisible();
    await expect(sheet.getByRole('button', { name: /Ali Nurlanov/ })).toHaveCount(0);
    await expect(sheet.getByRole('button', { name: s('fr.findMore').replace('{q}', 'mad') })).toBeVisible();
    await save('search');
  });
});
