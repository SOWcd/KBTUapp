// Review pictures use qa.py's fictional people and visible tabs; the switch (`admin friend-write`) is on here alone.
import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { test, expect, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (key: keyof typeof ru) => ru[key] as string;

for (const lang of ['ru', 'kk', 'en']) test(`proposed bot wording in ${lang}`, async ({ page }, info) => {
  const messages: [string, string][] = JSON.parse(execFileSync(process.env.QA_PYTHON || 'python3', ['-c',
    'import json, sys; from kbtu import texts; print(json.dumps([texts.bot_message(sys.argv[1], k) for k in ("friend_contact_ask", "friend_contact_yes")]))', lang],
  { cwd: resolve(import.meta.dirname, '../../server'), encoding: 'utf8' }));
  await page.bringToFront();
  await page.setContent(`<html lang="${lang}"><style>
    body { margin: 0; padding: 20px; font: 16px/1.5 system-ui; color: #111; background: #fff; }
    body.dark { color: #fff; background: #111; } h1 { font-size: 20px; } article { padding: 16px 0; border-bottom: 1px solid #888; }
    p { white-space: pre-line; } button { font: inherit; padding: 10px; }
    </style><body class="${info.project.metadata.theme}"><h1>Proposed bot wording</h1></body></html>`);
  await page.evaluate((messages) => {
    for (const [text, label] of messages) {
      const article = document.createElement('article'), paragraph = document.createElement('p'), button = document.createElement('button');
      paragraph.textContent = text; button.textContent = label;
      article.append(paragraph, button); document.body.append(article);
    }
  }, messages);
  if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/write-button/bot-${lang}-${info.project.name}.png`, animations: 'disabled' });
});

for (const width of [375, 320]) test.describe(`friend contact at ${width}`, () => {
  test.use({ viewport: { width, height: 812 }, deviceScaleFactor: 1 });
  test('profile, question and privacy setting', async ({ open, qa }, info) => {
    qa.sql(`INSERT INTO friendships (a, b, created_at) VALUES (2, 3, 1);
      DELETE FROM org_members WHERE user_id = 3;
      INSERT INTO meta (key, value) VALUES ('friend_write', 'on');
      UPDATE users SET tg_username = 'bota_example' WHERE id = 3;`);
    const save = async (p: Phone, name: string) => {
      await p.page.setViewportSize({ width, height: 812 });
      await p.page.bringToFront();
      await p.page.clock.fastForward(5000);
      await p.look(`friend contact ${name}`);
      if (process.env.PW_WS) {
        await p.page.screenshot({ path: `e2e/results/ux/write-button/${width}-${name}-${info.project.name}.png`, animations: 'disabled' });
        await expect(p.page).toHaveScreenshot(`write-button/${width}-${name}.png`, {
          style: '* { --gx: 0 !important; --gy: 0 !important; }',
        });
      }
    };
    const ali = await open('Ali', { path: '/?startapp=u_3' });
    const profile = ali.page.getByRole('dialog', { name: s('cap.person') });
    await expect(profile.getByRole('button', { name: s('inv.toButton'), exact: true })).toBeVisible();
    await expect(profile.getByRole('button', { name: s('person.writeShort'), exact: true })).toBeVisible();
    await save(ali, 'profile');
    await profile.getByRole('button', { name: s('person.writeShort'), exact: true }).click();
    await expect(profile.getByRole('button', { name: s('fr.writeWaitingShort'), exact: true })).toBeVisible();
    await save(ali, 'waiting');

    const bota = await open('Bota', { path: '/?startapp=fc_2_1' });
    await bota.page.setViewportSize({ width, height: 812 });
    await bota.page.bringToFront();
    const question = bota.page.getByRole('dialog', { name: s('cap.person') });
    await expect(question.getByRole('button', { name: s('inv.toButton'), exact: true })).toBeVisible();
    await expect(question.getByText(s('fr.writeAskTitle'), { exact: true })).toBeVisible();
    for (const key of ['fr.writeYes', 'fr.writeNo'] as const) await expect(question.getByRole('button', { name: s(key), exact: true })).toBeInViewport({ ratio: 1 });
    await save(bota, 'question');
    const card = bota.page.waitForResponse((r) => r.url().endsWith('/api/users/2') && r.request().method() === 'GET'); // the profile again: it says the Yes stands
    await question.getByRole('button', { name: s('fr.writeYes'), exact: true }).click();
    await card;
    await expect(question.getByText(s('fr.writeAskTitle'), { exact: true })).toBeHidden();
    const given = async () => (await bota.api<{ contactGiven?: true }>('/api/users/2')).contactGiven;
    await expect.poll(given).toBe(true);
    await question.getByRole('button', { name: s('common.more'), exact: true }).click();
    await expect(bota.page.getByText(s('fr.writeStop'), { exact: true })).toBeVisible();
    await save(bota, 'stop');
    await bota.page.getByText(s('fr.writeStop'), { exact: true }).click();
    await expect.poll(given).toBeUndefined();
    await bota.back.press();
    await expect(question).toBeHidden();
    await bota.page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.profile')}`) }).click();
    await bota.page.getByRole('button', { name: s('me.settings'), exact: true }).click();
    await bota.page.getByRole('button', { name: s('set.privacy'), exact: true }).click();
    const privacy = bota.page.getByRole('region', { name: s('set.privacy'), exact: true });
    await expect(privacy).toBeVisible();
    await expect(privacy.getByRole('switch', { name: s('fr.writeSetting'), exact: true })).not.toBeChecked();
    await privacy.getByText(s('fr.writeSettingText'), { exact: true }).scrollIntoViewIfNeeded();
    await save(bota, 'settings');
  });
});
