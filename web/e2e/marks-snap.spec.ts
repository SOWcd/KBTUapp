// A club's word on a member (server logic/marks.py, lib/marks.ts), its three places at 375 and 320 px in both themes:
// a President marking a member in the club's Team, the member's own list in Settings -> Privacy (one hidden), and the
// application in another club's inbox with the quiet line, the hidden mark nowhere on it. Pictures for a person to look
// at (e2e/results/ux, CI's artifact `ux-*`: never compared, never committed).
import { mkdirSync } from 'node:fs';
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/ux';
const s = (k: keyof typeof ru) => (ru[k] as string).replace(/\u00ad/g, ''); // names drop soft hyphens

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) test(`marks: giving, my own list, the application's line, ${width}`, async ({ open, qa }, info) => {
  // Debate Club (900): Bota its President, Ali a member; Open Mic (1, Dana its Vice) takes applications
  qa.sql(`INSERT INTO orgs (id, slug, kind, name, short, abbr, emoji, created_at) VALUES (900, 'debate', 'club', 'Debate Club', 'DC', 'Debate', 'crown_3d', strftime('%s'));
    INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (900, 3, 'president', strftime('%s')), (900, 2, 'member', strftime('%s'));
    UPDATE orgs SET recruiting = 1 WHERE id = 1;`);
  const shot = async (p: Phone, which: string) => {
    await p.page.clock.fastForward(3000);
    await p.look(`${width}-marks-${which}`);
    if (process.env.PW_WS) { mkdirSync(OUT, { recursive: true }); await p.page.screenshot({ path: `${OUT}/${width}-marks-${which}-${info.project.metadata.theme}.png`, animations: 'disabled' }); }
  };

  // 1. Bota marks Ali in the club's Team: two qualities checked by tap
  const bota = await open('Bota', { path: '/?startapp=tm_900' });
  await bota.page.setViewportSize({ width, height });
  await bota.page.getByRole('dialog').filter({ hasText: 'Debate Club' }).last().getByRole('button', { name: /Nurlanov/ }).first().click();
  const member = bota.page.getByRole('dialog').last();
  for (const k of ['qual.responsible', 'qual.languages'] as const) await member.getByRole('button', { name: s(k), exact: true }).click();
  await expect.poll(() => bota.api<{ marks: string[] }>('/api/orgs/900/members/2/marks').then((x) => x.marks)).toEqual(['responsible', 'languages']);
  await member.getByText(s('qual.title'), { exact: true }).scrollIntoViewIfNeeded();
  await shot(bota, 'giving');
  await bota.api('/api/orgs/900/members/2/marks/punctual', {}, 'PUT');

  // 2. Ali hides one in Settings -> Privacy, then applies to Open Mic
  const ali = await settled(await open('Ali', { path: '/' }));
  await ali.page.setViewportSize({ width, height });
  await ali.page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.profile'), exact: true }).click();
  await ali.page.getByRole('button', { name: s('me.settings'), exact: true }).click();
  await ali.page.getByRole('region', { name: s('me.settings'), exact: true }).getByRole('button', { name: new RegExp(`^${s('set.privacy')}`) }).click();
  const privacy = ali.page.getByRole('region', { name: s('set.privacy'), exact: true });
  const punctual = privacy.getByRole('switch', { name: new RegExp(s('qual.punctual')) });
  await expect(punctual).toBeChecked();
  await punctual.locator('xpath=..').click(); // the input sits under its track (privacy.spec flip)
  await expect(punctual).not.toBeChecked();
  await punctual.scrollIntoViewIfNeeded();
  await shot(ali, 'mine');
  await ali.api('/api/orgs/1/join-requests', {});

  // 3. Dana reads the application: Debate's word, the hidden one left out
  const dana = await open('Dana', { path: '/?startapp=jr_1' });
  await dana.page.setViewportSize({ width, height });
  const inbox = dana.page.getByRole('dialog').last();
  const line = s('qual.line').replace('{club}', 'Debate').replace('{list}', `${s('qual.responsible').toLowerCase()}, ${s('qual.languages').toLowerCase()}`);
  await expect(inbox.getByText(line, { exact: true })).toBeVisible();
  await expect(inbox).not.toContainText(s('qual.punctual').toLowerCase());
  await shot(dana, 'application');
});
