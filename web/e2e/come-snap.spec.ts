// The app's asks to come into its Telegram channel, its group and the Forum's channel (src/screens/join, server
// logic/appchats.py), in both looks, at 375 px in both themes (the snap-* projects). Review pictures only
// (e2e/results/ux: looked at, never compared, never committed). Checks what the asks promise: nothing while the switch
// is off, never at the entry, a "no" ends it on the server.
import { mkdirSync, writeFileSync } from 'node:fs';
import { test, expect, settled, type Phone, type Qa } from './fixtures';
import en from '../src/lib/i18n/en';
import kk from '../src/lib/i18n/kk';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const ALI = 2, DAY = 86400;
const words = { ru, kk, en };
type Look = 'a' | 'b';

/** The switch on; Telegram has said Ali is in none of the three; his account is days old; the bot can write to him (no
 *  other moment this launch). */
const on = (qa: Qa, look: Look, now: number) => qa.sql(`INSERT OR REPLACE INTO meta (key, value) VALUES ('join_ask', '${look}');
  INSERT INTO app_chats (user_id, known, checked_at) VALUES (${ALI}, 7, ${now}) ON CONFLICT (user_id) DO UPDATE SET known = 7, channel = 0, grp = 0, forum = 0, checked_at = ${now};
  UPDATE users SET created_at = created_at - 5 * ${DAY}, can_dm = 1 WHERE id = ${ALI};`);
/** He said no to the channel a month ago and is here most days: the group's turn. */
const active = (qa: Qa, look: Look, now: number) => qa.sql(`INSERT INTO join_asks (user_id, kind, look, said, at) VALUES (${ALI}, 'channel', '${look}', 'no', ${now - 30 * DAY});
  ${[0, 1, 2, 3, 4].map((i) => `INSERT OR IGNORE INTO visits (day, user_id) VALUES (${Math.floor((now + 5 * 3600) / DAY) - i}, ${ALI});`).join('\n')}
  INSERT INTO fchan_posts (user_id, body, status, created_at) VALUES (${ALI}, 'Who is going to the hackathon?', 'gone', ${now - DAY});`);
const shot = async (p: Phone, step: string, theme: string) => {
  await p.page.clock.fastForward(1500);
  await p.look(`come ${step}`);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/come-${step}-${theme}.png`, animations: 'disabled' });
};
/** Something opened and closed: the first free screen after the entry. */
async function lookedAtSomething(p: Phone) {
  await p.page.getByRole('button', { name: 'Board games night', exact: true }).first().click();
  await expect(p.page.getByRole('dialog').first()).toBeVisible();
  await p.page.clock.fastForward(1000);
  await p.back.press();
  await expect(p.page.getByRole('dialog')).toHaveCount(0);
}
const forumTab = (p: Phone) => p.page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
const due = async (p: Phone) => (await p.api<{ join?: unknown }>('/api/me')).join;
const card = (p: Phone, key: keyof typeof ru) => p.page.getByRole('region', { name: s(key), exact: true });
async function sheet(p: Phone) {
  const d = p.page.getByRole('dialog', { name: s('come.cap'), exact: true });
  for (let i = 0; i < 5 && !(await d.isVisible()); i++) await p.page.clock.fastForward(1000); // the moments' queue polls
  await expect(d).toBeVisible();
  return d;
}

test('off: nobody is asked anywhere', async ({ open, qa }, info) => {
  on(qa, 'a', info.project.metadata.now as number);
  qa.sql(`DELETE FROM meta WHERE key = 'join_ask';`);
  const p = await settled(await open('Ali'));
  expect(await due(p)).toBeUndefined();
  await lookedAtSomething(p);
  await forumTab(p);
  await p.page.clock.fastForward(3000);
  await expect(p.page.getByText(s('come.no'))).toHaveCount(0);
});

test('look A: a card in the flow, for the channel, the group and the Forum', async ({ open, qa }, info) => {
  const now = info.project.metadata.now as number, theme = info.project.metadata.theme as string;
  on(qa, 'a', now);
  let p = await settled(await open('Ali'));
  await expect(card(p, 'come.channel')).toHaveCount(0); // never the entry's first sight
  await lookedAtSomething(p);
  await expect(card(p, 'come.channel')).toBeVisible();
  await shot(p, 'a-channel', theme);
  await card(p, 'come.channel').getByRole('button', { name: s('come.no'), exact: true }).click();
  await expect(card(p, 'come.channel')).toHaveCount(0);
  await expect.poll(() => due(p)).toBeUndefined();

  // the Forum's own, on another day: there before the tab is opened, and a no is final
  qa.sql(`UPDATE join_asks SET at = at - 2 * ${DAY};`);
  p = await settled(await open('Ali'));
  await forumTab(p);
  await expect(card(p, 'come.forum')).toBeVisible();
  await shot(p, 'a-forum', theme);
  await card(p, 'come.forum').getByRole('button', { name: s('come.no'), exact: true }).click();
  await expect(card(p, 'come.forum')).toHaveCount(0);

  qa.sql(`DELETE FROM join_asks;`);
  active(qa, 'a', now);
  p = await settled(await open('Ali'));
  await lookedAtSomething(p);
  await expect(card(p, 'come.group')).toBeVisible();
  await shot(p, 'a-group', theme);
});

test('look B: a sheet once the screen is free, for the channel, the group and the Forum', async ({ open, qa }, info) => {
  const now = info.project.metadata.now as number, theme = info.project.metadata.theme as string;
  on(qa, 'b', now);
  let p = await settled(await open('Ali'));
  await p.page.clock.fastForward(5000);
  await expect(p.page.getByRole('dialog')).toHaveCount(0); // never at the entry
  await lookedAtSomething(p);
  let d = await sheet(p);
  await expect(d.getByText(s('come.channel2'))).toBeVisible();
  await shot(p, 'b-channel', theme);
  await d.getByRole('button', { name: s('come.no'), exact: true }).click();
  await expect(p.page.getByRole('dialog')).toHaveCount(0);
  await expect.poll(() => due(p)).toBeUndefined();

  qa.sql(`UPDATE join_asks SET at = at - 2 * ${DAY};`);
  p = await settled(await open('Ali'));
  await forumTab(p);
  d = await sheet(p);
  await expect(d.getByText(s('come.forumTgSub'))).toBeVisible();
  await shot(p, 'b-forum', theme);
  await d.getByRole('button', { name: s('come.no'), exact: true }).click();

  qa.sql(`DELETE FROM join_asks;`);
  active(qa, 'b', now);
  p = await settled(await open('Ali'));
  await lookedAtSomething(p);
  d = await sheet(p);
  await expect(d.getByText(s('come.group1'))).toBeVisible();
  await shot(p, 'b-group', theme);
});

function postSignup(qa: Qa) {
  qa.sql(`INSERT INTO meta (key, value) VALUES ('join_offer', 'on');
    INSERT INTO app_chats (user_id, known) VALUES (${ALI}, 27);`);
}

for (const [width, height, lang] of [[320, 568, 'kk'], [375, 812, 'ru'], [430, 932, 'en']] as const) {
  test(`post-signup offer at ${width}px in ${lang}`, async ({ open, qa }, info) => {
    const tr = words[lang];
    postSignup(qa);
    qa.sql(`DELETE FROM registrations WHERE event_id = 2 AND user_id = ${ALI};`);
    const p = await settled(await open('Ali', { platform: 'tdesktop', beforeOpen: async (page) => {
      await page.setViewportSize({ width, height });
      await page.addInitScript((language) => localStorage.setItem('kb-lang', language), lang);
    } }));
    const { page } = p;
    await page.getByRole('button', { name: 'Board games night', exact: true }).first().click();
    const event = page.getByRole('dialog', { name: tr['cap.event'], exact: true });
    const offer = page.getByRole('dialog', { name: tr['come.offerTitle'], exact: true });
    await expect(offer).toHaveCount(0);
    await event.getByRole('button', { name: tr['event.go'], exact: true }).click();
    await expect(event.getByRole('button', { name: tr['event.ticket'], exact: true })).toBeVisible();
    const join = offer.getByRole('button', { name: tr['come.offerGo'], exact: true });
    await expect(join).toBeInViewport({ ratio: 1 });
    const back = offer.getByRole('button', { name: tr['web.back'], exact: true });
    await expect(back).toBeVisible();
    await expect(offer.getByRole('button')).toHaveCount(2);
    await expect(offer).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(back).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(join).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(back).toBeFocused();
    await shot(p, `offer-${width}`, info.project.metadata.theme as string);
    await back.click();
    await expect(offer).toHaveCount(0);
    expect(await p.api('/api/me/join/show', { event: 2 })).toEqual([]);
    await expect(event.getByRole('button', { name: tr['event.ticket'], exact: true })).toBeVisible();
  });
}

async function paid(p: Phone, qa: Qa, now: number, team: boolean) {
  const { page } = p;
  await page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  const event = page.getByRole('dialog', { name: s('cap.event'), exact: true });
  const price = s('event.goPrice').split('{')[0];
  await event.getByRole('button', { name: new RegExp(`^${price}`) }).click();
  const payment = page.getByRole('dialog', { name: s('pay.title'), exact: true });
  const offer = page.getByRole('dialog', { name: s('come.offerTitle'), exact: true });
  await expect(payment).toBeVisible();
  await page.clock.fastForward(2000);
  await expect(offer).toHaveCount(0);

  // An accepted receipt arriving through the bot while the pay sheet was open. On return it reads the server.
  qa.sql(`INSERT INTO files (sha256, kind, mime, bytes, path, created_at)
      VALUES ('qa-offer', 'receipt', 'image/webp', 1, 'qa-offer', ${now + 60});
    INSERT INTO receipts (registration_id, file_id, via, reviewed_at, created_at)
      SELECT id, last_insert_rowid(), 'bot', created_at, created_at FROM registrations WHERE event_id = 1 AND user_id = ${ALI};
    UPDATE registrations SET status = 'going', hold_until = NULL WHERE event_id = 1 AND user_id = ${ALI};`);
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await expect(payment).toHaveCount(0);
  if (team) {
    await expect(event.getByRole('button', { name: s('event.ticket'), exact: true })).toBeVisible();
  } else {
    const ticket = page.getByRole('group', { name: s('event.ticket'), exact: true });
    await expect(ticket.getByText(s('tk.code'), { exact: true })).toBeVisible();
    await page.clock.fastForward(2000);
    await expect(offer).toHaveCount(0);
  }
  return offer;
}

for (const team of [false, true]) {
  test(`post-signup offer after ${team ? 'a paid team' : 'an individual paid'} sign-up`, async ({ open, qa }, info) => {
    const now = info.project.metadata.now as number;
    postSignup(qa);
    if (team) qa.sql(`UPDATE events SET team_min = 2, team_max = 4 WHERE id = 1;
      INSERT INTO team_consents (user_id, version, at) VALUES (${ALI}, 'tm1', ${now});`);
    const p = await settled(await open('Ali', { platform: 'tdesktop' }));
    await p.page.emulateMedia({ reducedMotion: 'no-preference' });
    const offer = await paid(p, qa, now, team);
    if (!team) await p.back.press();
    await expect(offer.getByRole('button', { name: s('come.offerGo'), exact: true })).toBeVisible();
    await expect(offer.getByRole('button', { name: s('web.back'), exact: true })).toHaveCount(0);
    expect(await p.back.shown()).toBe(true);
    await p.back.press();
    await expect(offer).toHaveCount(0);
  });
}

if (process.env.JOIN_OFFER_FILM) {
  test('post-signup offer film', async ({ open, page, qa }, info) => {
    const theme = info.project.metadata.theme as string;
    const dir = 'e2e/results/offer-frames';
    mkdirSync(`${dir}/${theme}`, { recursive: true });
    postSignup(qa);
    const p = await settled(await open('Ali', { platform: 'tdesktop' }));
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    const offer = await paid(p, qa, info.project.metadata.now as number, false);
    const cdp = await page.context().newCDPSession(page);
    const frames: { file: string; time: number }[] = [];
    cdp.on('Page.screencastFrame', ({ data, metadata, sessionId }) => {
      void cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {});
      if (metadata.timestamp === undefined) return;
      const file = `${theme}/${frames.length}.jpg`;
      writeFileSync(`${dir}/${file}`, Buffer.from(data, 'base64'));
      frames.push({ file, time: metadata.timestamp });
    });
    await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 90, maxWidth: 375, maxHeight: 812 });
    await expect.poll(() => frames.length).toBeGreaterThan(0);
    await p.back.press();
    await expect(offer.getByRole('button', { name: s('web.back'), exact: true })).toBeVisible();
    await expect(offer.locator('.back')).toHaveCSS('opacity', '1');
    await page.screenshot({ path: `e2e/results/ux/join-offer-${theme}.png` });
    await cdp.send('Page.stopScreencast');
    await cdp.detach();
    expect(frames.length).toBeGreaterThan(20);
    expect(frames.at(-1)!.time - frames[0].time).toBeLessThan(6);
    const timeline = frames.map(({ file, time }, i) =>
      `file '${file}'\nduration ${Math.max(0.001, (frames[i + 1]?.time ?? time + 0.4) - time).toFixed(4)}`);
    timeline.push(`file '${frames.at(-1)!.file}'`);
    writeFileSync(`${dir}/${theme}.ffconcat`, timeline.join('\n') + '\n');
  });
}
