// Spy (Profile -> Games): a whole round against the real server. Dana makes the room on her phone; Ali and Bota come
// in by its code and play through the API, as their phones would. The pictures of each state: snap.spec.ts.
import { test, expect } from './fixtures';
import type { Who } from './fixtures';
import ru from '../src/lib/i18n/ru';

type Room = { id: number; v: number; phase: string; role?: string; players: { id: number }[]; me: number };

test('a round of Spy: a room, three players, the role, the vote, the reveal, one more round', async ({ open, qa, request }) => {
  const dana = await open('Dana'), { page } = dana;
  await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['tab.profile'], exact: true }).click();
  await page.getByRole('button', { name: ru['games.title'], exact: true }).click();
  await page.locator('[data-game=spy]').click(); // the Games picker
  const sheet = page.getByRole('dialog').filter({ has: page.locator('.home, .phase') });
  await sheet.locator('.home .btn.k-primary').click();
  const code = (await sheet.locator('.digits').innerText()).replace(/\D/g, '');
  expect(code).toMatch(/^\d{4}$/);
  const main = sheet.locator('.foot .island .btn'); // the island's one action: Start, Confirm, One more round
  await expect(main).toHaveCount(0); // alone: no Start yet
  await dana.look('spy lobby');

  // the other two, as their phones would call
  const call = (who: Who) => async (path: string, body: unknown): Promise<{ room?: Room } & Room> => {
    const init = new URLSearchParams(qa.link(who).split('#')[1]).get('tgWebAppData')!;
    const r = await request.post(`${qa.url}/api/rooms${path}`, { headers: { Authorization: `tma ${init}` }, data: body });
    expect(r.ok(), `${who} ${path}: ${r.status()}`).toBe(true);
    return r.json();
  };
  const others = [call('Ali'), call('Bota')];
  // a player already in gets the room back: its version now, for the move
  const act = async (c: (typeof others)[number], m: (r: Room) => object | null) => {
    const r = await c('/join', { code }), move = m(r);
    if (move) await c(`/${r.id}`, { id: crypto.randomUUID(), v: r.v, ...move });
  };
  for (const c of others) await act(c, () => null);

  await main.click(); // Start, once her phone has seen the three
  const secret = sheet.locator('.env');
  await expect(secret).toBeVisible();
  const box = (await secret.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await expect(secret.locator('.big')).toBeVisible();
  await dana.look('spy role');
  await page.mouse.up();
  await expect(secret.locator('.big')).toHaveCount(0);

  await sheet.locator('.foot .dock.mid .btn').click(); // her call for the vote, and one more: two of three end the talk
  await act(others[0], () => ({ type: 'vote_now' }));
  await expect(sheet.locator('.cand')).toHaveCount(2);
  await sheet.locator('.cand').first().click();
  await expect(sheet.locator('.cand').first()).toHaveAttribute('aria-pressed', 'true');
  await dana.look('spy vote');
  await main.click(); // Confirm: her pick is final
  await expect(main).toHaveCount(0);
  await expect(sheet.locator('.sum span')).toContainText('1'); // her vote is in before the others' end the vote
  // each of the others votes for Dana and confirms; whoever the spy is, the round then ends in a guess or at once
  for (const c of others) { await act(c, (r) => ({ type: 'vote', target: r.players[0].id })); await act(c, () => ({ type: 'confirm' })); }
  for (const c of others) await act(c, (r) => (r.phase === 'guess' && r.role === 'spy' ? { type: 'guess', location: 'library' } : null));
  const mine = await dana.api<Room>('/api/rooms/join', { code });
  if (mine.phase === 'guess') await dana.api(`/api/rooms/${mine.id}`, { id: crypto.randomUUID(), v: mine.v, type: 'guess', location: 'library' });
  await expect(sheet.locator('header.end')).toBeVisible();
  await dana.look('spy reveal');
  await main.click(); // the host (Leave beside it): one more round, in the same room
  await expect(sheet.locator('.digits')).toHaveText(code.split('').join(''));
  await expect(sheet.locator('.seats li')).toHaveCount(3);
});
