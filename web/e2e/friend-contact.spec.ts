// The three tap outcomes use the real server: one question, permission, and no current handle.
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (key: keyof typeof ru) => ru[key] as string;

test('Write asks once, opens only an allowed current handle, and explains a missing handle', async ({ open, qa }) => {
  qa.sql(`INSERT INTO friendships (a, b, created_at) VALUES (2, 3, 1);
    DELETE FROM org_members WHERE user_id = 3;
    INSERT INTO meta (key, value) VALUES ('friend_write', 'on');
    UPDATE users SET tg_username = 'bota_example' WHERE id = 3;`);
  const ali = await open('Ali', { path: '/?startapp=u_3' });
  const sheet = ali.page.getByRole('dialog', { name: s('cap.person') });
  const write = () => sheet.getByRole('button', { name: s('person.writeShort'), exact: true });
  const waiting = () => sheet.getByRole('button', { name: s('fr.writeWaitingShort'), exact: true });
  const links = () => ali.page.evaluate(() => (window as unknown as {
    __tg: { events: [string, { path_full?: string }][] };
  }).__tg.events.filter(([event]) => event === 'web_app_open_tg_link').map(([, data]) => data.path_full));

  await expect(write()).toBeVisible();
  await expect(sheet.getByRole('button', { name: s('inv.toButton'), exact: true })).toBeVisible();
  expect((await ali.api<{ username: string | null }>('/api/users/3')).username).toBeNull();
  await write().click();
  await expect(waiting()).toBeVisible();
  await expect(ali.page.getByText(s('fr.writeWaiting'), { exact: true })).toBeVisible();
  await waiting().click();
  expect(await links()).toEqual([]);

  const bota = await open('Bota', { path: '/?startapp=fc_2_1' });
  await bota.page.bringToFront();
  const question = bota.page.getByRole('dialog', { name: s('cap.person') });
  await expect(question.getByText(s('fr.writeAskTitle'), { exact: true })).toBeVisible();
  const requests = await bota.api<{ contactRequests: { id: number }[] }>('/api/friends');
  expect(requests.contactRequests).toHaveLength(1);
  await question.getByRole('button', { name: s('fr.writeYes'), exact: true }).click();
  await expect.poll(async () => (await bota.api<{ contactRequests: unknown[] }>('/api/friends')).contactRequests).toEqual([]);

  // Close Bota's page before simulating a handle change. Her signed launch omits the username, so requests can clear it.
  await bota.page.close();
  await ali.page.bringToFront();
  qa.sql("UPDATE users SET tg_username = 'bota_current_example' WHERE id = 3;");
  const [contact] = await Promise.all([
    ali.page.waitForResponse(r => r.url() === `${qa.url}/api/friends/3/contact` && r.request().method() === 'POST'),
    waiting().click(),
  ]);
  expect(await contact.json()).toEqual({ state: 'ready', username: 'bota_current_example' });
  await expect.poll(links).toEqual(['/bota_current_example']);
  await expect(write()).toBeVisible();
  expect(await ali.page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))).not.toContain('bota_current_example');

  const again = await open('Ali', { path: '/?startapp=u_3' });
  await expect(again.page.getByRole('dialog', { name: s('cap.person') }).getByText(s('fr.writeAllowed'), { exact: true })).toBeVisible();

  qa.sql('UPDATE users SET tg_username = NULL WHERE id = 3;');
  await ali.page.bringToFront();
  await write().click();
  await expect(ali.page.getByText(s('fr.writeUnavailable'), { exact: true })).toBeVisible();
  expect(await links()).toEqual(['/bota_current_example']);
  await ali.look('write without a username');
});
