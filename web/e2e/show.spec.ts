// The roll call (Studio's one check-in button): the organizer (Dana) taps it and its QR is on her phone; a laptop's
// /show, paired by its link, shows the same code; a member (Ali) scans it (the app opens on ci_<session>_<slot>_<sig>)
// and both count him. Then the board: a pasted list, the scan put on its row by a tap, Finish.
import { test, expect, type Phone } from './fixtures';
import main from '../src/lib/i18n/ru';
import staff from '../src/lib/i18n/staff.ru';

const ru = { ...main, ...staff };

const T = (k: string, vars: Record<string, string | number> = {}) =>
  ((ru as Record<string, unknown>)[k] as string).replace(/\{(\w+)\}/g, (_, v) => String(vars[v] ?? ''));

type ScreenState = { code: string; session?: number; param?: string | null; done?: number; expected?: number };

/** The launch's own moments a person waves away (the home-screen app's offer, a new award's card): out of the flow's way
 *  whenever they show up. */
async function calm(phone: Phone): Promise<Phone> {
  const p = phone.page;
  await p.addLocatorHandler(p.getByRole('button', { name: T('inst.later') }), (b) => b.click());
  // the award's own card (its kicker): Back closes it, as it closes every full-screen overlay
  await p.addLocatorHandler(p.getByText(T('unlock.kicker'), { exact: true }).first(), () => phone.back.press());
  return phone;
}

/** What the laptop's tab shows, asked the way it asks (its secret stays in its sessionStorage). */
async function screenState(screen: Phone): Promise<ScreenState> {
  const secret = await screen.page.evaluate(() => sessionStorage.getItem('kb-show') ?? '');
  expect(secret, 'the screen has paired with the server').not.toBe('');
  const r = await screen.page.request.get(new URL('/api/screen', screen.page.url()).href, { headers: { 'X-Screen': secret } });
  expect(r.ok()).toBe(true);
  return r.json();
}

const scanPopups = (p: Phone) => p.page.evaluate(() => (window as unknown as { __tg: { events: [string][] } }).__tg.events.filter((e) => e[0] === 'web_app_open_scan_qr_popup').length);

test('a roll call: one tap, a scan, the list, a big screen beside it', async ({ open }) => {
  const dana = await calm(await open('Dana'));
  const p = dana.page;
  // Dana: Clubs > Open Mic Club (Studio) > the roll call: started by the tap, its QR on this phone
  await p.getByRole('button', { name: T('page.clubs') }).first().click();
  await p.locator('section[aria-hidden="false"]').getByText('Open Mic Club', { exact: true }).first().click(); // the tab in view
  await p.getByRole('region', { name: 'Open Mic Club' }).getByRole('button', { name: T('roll.title'), exact: true }).click();
  await expect(p.getByText(T('roll.live'), { exact: true })).toBeVisible();
  await expect(p.getByRole('button', { name: T('roll.big') })).toBeEnabled(); // the code is drawn
  const sid = (await dana.api<{ checkin: { session: number } }>('/api/me')).checkin.session;
  type Board = { title: string; param: string; rows: unknown[] };
  let board = await dana.api<Board>(`/api/roll/${sid}`);
  if (board.rows.length) board = await dana.api<Board>(`/api/roll/${sid}/list`, undefined, 'DELETE'); // today's event gave its sign-ups: this flow pastes its own
  await dana.look('roll call started');

  // the laptop: /show in a plain browser shows its pairing QR; its link opened on Dana's phone binds it to her open session
  const screen = await open('Bota', { path: '/show' });
  await expect(screen.page.getByRole('heading', { name: T('scr.pairTitle') })).toBeVisible();
  const { code } = await screenState(screen);
  const pair = await calm(await open('Dana', { path: `/?startapp=sh_${code}` }));
  await pair.page.getByRole('region', { name: T('scr.page') }).getByRole('button', { name: board.title }).click();
  await expect(pair.page.getByText(T('scr.paired'))).toBeVisible();
  await expect(screen.page.getByText(T('scr.scan'))).toBeVisible();
  const count = screen.page.locator('.count');
  await expect(count).toHaveText('0');

  // Ali's phone camera reads the QR: Telegram opens the app on its start parameter
  const { param } = await screenState(screen);
  expect(param).toMatch(/^ci_\d+_\d+_[0-9a-f]{16}$/);
  const phone = await calm(await open('Ali', { path: `/?startapp=${param}` }));
  await expect(phone.page.getByText(T('ci.hDone'))).toBeVisible();
  await phone.look('checked in by the roll call');

  // both count him: the laptop (it polls every 2 s) and Dana's board
  await expect(count).toHaveText('1');
  const n = p.locator('.score .n');
  await expect(n).toHaveText('1');
  await dana.look('roll call counted');

  // a list pasted from the phone: Ali is on no row of it, one tap on him and one on a row puts him there
  await p.getByRole('button', { name: T('roll.list') }).click();
  await p.getByRole('textbox', { name: T('roll.list') }).fill('1. Zed Zedov; 24B030001\nYan Yanov; @yan_yanov');
  await p.getByRole('button', { name: T('roll.add') }).click();
  await expect(p.getByRole('radio', { name: `${T('roll.absent')} 2`, exact: true })).toBeChecked();
  await dana.look('roll call list');
  await p.getByRole('radio', { name: `${T('roll.other')} 1`, exact: true }).click();
  await p.locator('.people button').first().click();
  await expect(p.getByText(T('roll.whoText'))).toBeVisible();
  await dana.look('roll call linking');
  await p.getByRole('button', { name: /Zed Zedov/ }).click();
  await expect(p.getByRole('radio', { name: `${T('roll.came')} 1`, exact: true })).toBeChecked();
  await expect(p.getByRole('radio', { name: `${T('roll.other')} 0`, exact: true })).toBeVisible();
  // the other row by hand
  await p.getByRole('radio', { name: `${T('roll.absent')} 1`, exact: true }).click();
  await p.getByRole('button', { name: /Yan Yanov/ }).click();
  await expect(p.getByRole('radio', { name: `${T('roll.came')} 2`, exact: true })).toBeVisible();
  await expect(n).toHaveText('2');
  await dana.look('roll call board');

  await p.getByRole('button', { name: T('roll.finish'), exact: true }).click();
  await p.getByRole('button', { name: T('roll.finish'), exact: true }).last().click(); // the confirmation's
  await expect(p.getByText(new RegExp('^' + T('roll.ended')))).toBeVisible();
  await dana.look('roll call finished');
});
