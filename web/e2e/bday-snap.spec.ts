// The birthday card's whole road on a seeded server (qa.py --bday: Dana's birthday is today, nothing leaves the
// machine), at 375 px in both themes (the snap-* projects). Review pictures only (e2e/results/ux: looked at, never
// compared, never committed).
import { readFileSync } from 'node:fs';
import type { Locator } from '@playwright/test';
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const words = readFileSync(new URL('../src/lib/i18n/bday.ts', import.meta.url), 'utf8');
/** the Russian word of lib/i18n/bday.ts (its module needs Svelte's compiler) */
const b = (key: string) => {
  const m = words.match(new RegExp(`^  \\['${key}', '([^']+)'`, 'm'));
  if (!m) throw new Error(`no word ${key}`);
  return m[1];
};
const s = (k: keyof typeof ru) => ru[k] as string;
const sheet = (p: Phone, key: string) => p.page.getByRole('dialog', { name: b(key), exact: true });
type Mine = { date: string | null; friends: boolean; offer: boolean; chats: { title: string; yes: boolean }[]; card: { signs: { name: string }[] } | null; signed: unknown[] };
/** where a finger lands: the row's label over the input */
const flip = (sw: Locator) => sw.locator('xpath=..').click();
/** settled() for a link that lands on the Profile tab: the feed's event is not drawn there */
const landed = async (p: Phone) => {
  await expect(p.page.locator('nav').first()).toBeAttached(); // the dock hides under an open sheet
  await p.page.locator('.toast').waitFor({ timeout: 5000 }).catch(() => { /* no greeting this time */ });
  await p.page.clock.fastForward(10_000);
  return p;
};
const mine = (p: Phone) => p.api<Mine>('/api/bday');
// made-up people who signed Dana's card, each with a ready wish: the card signed by many
const SIGNERS = ['Aruzhan', 'Dias', 'Madina', 'Nursultan', 'Aigerim', 'Temirlan', 'Kamila', 'Yerlan', 'Zhansaya'];
const MANY = `DELETE FROM bday_signs;
  ${SIGNERS.map((n, i) => `INSERT OR IGNORE INTO users (id, tg_id, tg_first_name, tg_last_name, created_at, seen_at) VALUES (${900 + i}, ${90900 + i}, '${n}', 'Bekova', 1, 1);
  INSERT OR IGNORE INTO students (user_id, student_id, first_name, last_name, course, school, consent_version, consent_at, verified_at, synced_at) VALUES (${900 + i}, '23B9009${i}', '${n}', 'Bekova', 2, 'SITE', 'qa', 1, 1, 1);
  INSERT INTO bday_signs (card_id, user_id, wish, at) VALUES (1, ${900 + i}, ${[1, 1, 4, 2, 1, 5, 3, 4, 1][i]}, ${i + 1});`).join('\n  ')}`;

test.describe('the birthday card', () => {
  test.use({ qaArgs: ['--bday'] });
  let theme = '';
  test.beforeEach(({}, info) => { theme = info.project.metadata.theme as string; }); // eslint-disable-line no-empty-pattern
  const shot = async (p: Phone, step: string) => {
    await p.page.clock.fastForward(1500);
    await p.look(`bday ${step}`);
    if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/bday-${step}-${theme}.png`, animations: 'disabled' });
  };

  test('signing from a chat, then my own date, a chat, and everything deleted', async ({ open }) => {
    const p = await settled(await open('Ali', { path: '/?startapp=bd_qa-birthdays-week' }));
    const sign = sheet(p, 'sign');
    const dana = sign.getByRole('button', { name: b('w3'), exact: true }).first();
    await dana.click();
    await expect(dana).toHaveAttribute('aria-pressed', 'true');
    await expect(sign.getByText(b('week'), { exact: true })).toBeVisible(); // Bota's is tomorrow: only "this week"
    await sign.getByRole('button', { name: b('takeBack'), exact: true }).click();
    await expect.poll(async () => (await mine(p)).signed.length).toBe(0);
    await dana.click();
    await expect.poll(async () => (await mine(p)).signed.length).toBe(1);
    await shot(p, 'sign');
    await sign.getByRole('button', { name: b('wantGo'), exact: true }).first().click();

    const card = sheet(p, 'title');
    await card.getByRole('button', { name: b('fromTg').replace('{date}', '').trim() }).click(); // what his Telegram shows
    await shot(p, 'offer');
    await card.getByRole('button', { name: s('birthday.save'), exact: true }).click();
    await expect(card.getByRole('switch').first()).toBeVisible();
    let now = await mine(p);
    expect([now.date, now.friends, now.chats.some((c) => c.yes)]).toEqual(['03-14', false, false]); // the date alone allows nobody
    await flip(card.getByRole('switch', { name: b('friends'), exact: true }));
    await flip(card.getByRole('switch', { name: 'Open Mic crew', exact: true }));
    await expect.poll(async () => { now = await mine(p); return [now.friends, ...now.chats.filter((c) => c.yes).map((c) => c.title)]; }).toEqual([true, 'Open Mic crew']);
    await shot(p, 'date');
    await card.getByRole('button', { name: b('forget'), exact: true }).click();
    await p.page.getByRole('button', { name: s('pd.del'), exact: true }).last().click();
    await expect.poll(async () => (await mine(p)).date).toBeNull();
  });

  test('a final no', async ({ open }) => {
    const p = await landed(await open('Ali', { path: '/?startapp=bday' }));
    await sheet(p, 'title').getByRole('button', { name: b('no'), exact: true }).click();
    await expect.poll(async () => (await mine(p)).offer).toBe(false);
    await expect(p.page.getByRole('button', { name: s('bday.row') })).toBeVisible(); // the row stays, the offer is gone
    await shot(p, 'profile');
  });

  test('my card, signed or not, and the chats I run', async ({ open, qa }) => {
    let p = await landed(await open('Dana', { path: '/?startapp=bday' }));
    await expect(sheet(p, 'title').getByText(b('w2'))).toBeVisible(); // Bota's wish
    await shot(p, 'mine');
    await sheet(p, 'title').getByRole('button', { name: b('run'), exact: true }).click();
    await expect(sheet(p, 'title').getByText(b('runCap'), { exact: true })).toBeVisible();
    await sheet(p, 'title').getByText(b('runCap'), { exact: true }).scrollIntoViewIfNeeded();
    await shot(p, 'run');
    qa.sql('DELETE FROM bday_signs');
    p = await landed(await open('Dana', { path: '/?startapp=bday' }));
    await expect(sheet(p, 'title').getByText(b('app'), { exact: true })).toBeVisible(); // still a whole card, no empty count
    await shot(p, 'unsigned');
  });

  // the card in its four states, on a usual phone and a small one
  for (const width of [375, 320]) test(`signed by many, the signing, the offer, signed by nobody: ${width}`, async ({ open, qa }) => {
    test.slow(); // four phones in a row
    // each of the four is a page of its own, so each takes the width
    const phone = async (who: 'Dana' | 'Ali', path: string) => {
      const p = await open(who, { path });
      await p.page.setViewportSize({ width, height: width === 320 ? 568 : 812 });
      return p;
    };
    qa.sql(MANY);
    const dana = await landed(await phone('Dana', '/?startapp=bday'));
    await expect(sheet(dana, 'title').getByText('Zhansaya')).toBeAttached();
    await shot(dana, `card-${width}-many`);
    const ali = await settled(await phone('Ali', '/?startapp=bd_qa-birthday-today'));
    await sheet(ali, 'sign').getByRole('button', { name: b('w3'), exact: true }).click();
    await expect.poll(async () => (await mine(ali)).signed.length).toBe(1);
    await shot(ali, `card-${width}-sign`);
    const offer = await landed(await phone('Ali', '/?startapp=bday'));
    await expect(sheet(offer, 'title').getByText(b('byClub'), { exact: false })).toBeAttached();
    await shot(offer, `card-${width}-offer`);
    qa.sql('DELETE FROM bday_signs');
    const alone = await landed(await phone('Dana', '/?startapp=bday'));
    await expect(sheet(alone, 'title').getByText(b('app'), { exact: true })).toBeAttached();
    await shot(alone, `card-${width}-none`);
  });

  // nothing lies over the sentence the button asks a yes to: a small phone and a usual one, each language
  for (const width of [320, 375]) for (const [i, lang] of ['ru', 'kk', 'en'].entries()) test(`the offer's consent is whole over its button: ${width} ${lang}`, async ({ page, open }) => {
    const w = (key: string) => [...words.slice(words.indexOf(`  ['${key}', `)).matchAll(/'((?:[^'\\]|\\.)*)'/g)][i + 1][1].replaceAll("\\'", "'");
    await page.addInitScript((l) => { try { localStorage.setItem('kb-lang', l); } catch { /* storage blocked */ } }, lang);
    await page.setViewportSize({ width, height: width === 320 ? 568 : 812 });
    const p = await landed(await open('Ali', { path: '/?startapp=bday' }));
    const card = page.getByRole('dialog', { name: w('title'), exact: true });
    await expect(card.getByText(w('byClub'))).toBeVisible();
    await shot(p, `offer-${width}-${lang}-open`);
    // this Chromium has no Kazakh month names, as on any computer: ours stand in (lib/i18n/kkDates.ts)
    if (lang === 'kk') await expect(card.getByRole('button', { name: '14 \u043d\u0430\u0443\u0440\u044b\u0437' })).toBeAttached();
    await card.locator('.agree').scrollIntoViewIfNeeded();
    await expect.poll(() => card.locator('.agree').evaluate((el) => {
      const line = el.querySelector('p')!, r = line.getBoundingClientRect(), save = el.querySelector('button')!.getBoundingClientRect(), x = r.left + r.width / 2;
      const seen = [r.top + 2, r.top + r.height / 2, r.bottom - 2].every((y) => line.contains(document.elementFromPoint(x, y)));
      return seen && save.top >= r.bottom && save.top - r.bottom < 24 && save.bottom <= innerHeight;
    })).toBe(true);
    await expect(card.locator('.agree p')).toHaveText(w('consent'));
    await shot(p, `offer-${width}-${lang}`);
  });

  test('a friend signs from the profile', async ({ open }) => {
    const p = await settled(await open('Ali', { path: '/?startapp=u_1' }));
    const row = p.page.getByRole('dialog').getByRole('button', { name: s('bday.friend') });
    await expect(row).toBeVisible();
    await shot(p, 'friend');
    await row.click();
    await sheet(p, 'sign').getByRole('button', { name: b('w1'), exact: true }).click();
    await expect.poll(async () => (await mine(p)).signed.length).toBe(1);
  });

  test('a club pauses its chat in Studio', async ({ open }) => {
    const p = await settled(await open('Dana', { path: '/?startapp=ce_1' }));
    const group = p.page.locator('.grp').filter({ hasText: b('org') });
    const on = group.getByRole('switch', { name: 'Open Mic crew', exact: true });
    await expect(on).toBeChecked();
    await group.scrollIntoViewIfNeeded();
    await shot(p, 'studio');
    await flip(on);
    await expect.poll(() => p.api<number[]>('/api/orgs/1/chats/bday')).toEqual([]);
  });
});

test('off: nothing of it anywhere', async ({ open }) => {
  const p = await landed(await open('Ali', { path: '/?startapp=bday' }));
  await expect(p.page.getByRole('dialog')).toHaveCount(0);
  await expect(p.page.getByText(s('bday.offer'))).toHaveCount(0);
});
