// A profile opened from a club's Team through the member's own sheet (Studio -> Team -> a row -> MemberSheet -> the
// name row), on Telegram for Android and iPhone. A student's Android recording (Dec 22) had the badge and a few medals
// alone, black under them and stale pieces of the sheets below drawn over it: every sheet and page under the top one
// kept its GPU tiles and the phone ran out (with Chromium's GPU memory capped, --force-gpu-mem-available-mb=72, the
// same picture comes back). What a tall sheet or a pane covers is hidden now (ui/Sheet `buried`, ui/Pane
// `pane-buried`), and Back shows it again. The 390x844 pictures of the profile are CI's artifact `memberprofile`.
import type { Page } from '@playwright/test';
import { test, expect, type Phone } from './fixtures';
import en from '../src/lib/i18n/en';

const tr = (k: keyof typeof en) => en[k] as string;
const hidden = (page: Page) => page.locator('.sheet').evaluateAll((els) => els.map((e) => getComputedStyle(e).visibility === 'hidden'));

async function profileFromTeam(p: Phone, row: RegExp, shot: string) {
  const page = p.page;
  const team = page.getByRole('dialog').filter({ hasText: 'Open Mic Club' }).last();
  await team.getByRole('button', { name: row }).first().click();
  await expect(page.locator('.sheet')).toHaveCount(2);
  const member = page.getByRole('dialog').last();
  // the member's sheet at rest over Team: Team is behind it, unseen, and paints nothing; the page under the Studio too
  await expect.poll(() => hidden(page), 'Team hidden under the member sheet').toEqual([true, false]);
  await expect(page.locator('.pane-buried')).toHaveCount(1);
  await member.getByRole('button', { name: row }).first().click();
  await expect(page.locator('.sheet')).toHaveCount(3);
  const person = page.getByRole('dialog').last();
  // the whole card: the Awards card and the Clubs list under the badge, on screen
  await expect(person.getByRole('heading', { name: tr('person.awards') })).toBeInViewport();
  await expect(person.getByRole('heading', { name: tr('person.clubs') })).toBeVisible();
  // the profile is as tall as its content: the member sheet stays drawn under it, dimmed
  await expect.poll(() => hidden(page), 'only Team hidden').toEqual([true, false, false]);
  await page.waitForTimeout(1500); // the rise, the height's glide and the badge's swing over
  await page.screenshot({ path: `e2e/results/memberprofile/${shot}.png` }); // (Playwright makes the folder)
  await p.look(`profile from the team ${row.source}`);
  await p.back.press();
  await expect(page.locator('.sheet')).toHaveCount(2);
  await expect(page.getByRole('dialog').last().getByRole('button', { name: row }).first()).toBeVisible(); // the member sheet again
  await p.back.press();
  // Team in sight again as the member sheet leaves
  await expect(page.locator('.sheet')).toHaveCount(1);
  await expect(team.getByRole('button', { name: row }).first()).toBeVisible();
  expect(await hidden(page)).toEqual([false]);
}

for (const platform of ['android', 'ios'] as const) {
  test(`a profile opened from a club's Team is whole, and Back goes down the stack (${platform})`, async ({ open, page, qa }) => {
    // Ali in the club too: a member below Dana (its Vice), so his row opens his member sheet, as hers does
    qa.sql(`INSERT INTO org_members (org_id, user_id, role, joined_at, role_id) VALUES (1, 2, 'member', strftime('%s'), (SELECT id FROM org_roles WHERE org_id = 1 AND level = 'member'))`);
    await page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'en'); } catch { /* storage blocked */ } });
    await page.setViewportSize({ width: 390, height: 844 });
    // tm_1: the club's Studio and its Team over it, as My clubs -> the club -> Team
    // (what her own row opens depends on the club's roles: before they arrive it is the profile, not her member sheet)
    const roles = page.waitForResponse((r) => /\/orgs\/1\/team$/.test(r.url()) && r.ok());
    const dana = await open('Dana', { path: '/?startapp=tm_1', platform });
    await roles;
    const team = page.getByRole('dialog').filter({ hasText: 'Open Mic Club' }).last();
    await expect(team.getByRole('button', { name: /Seitova/ }).first()).toBeVisible();
    await profileFromTeam(dana, /Seitova/, `own-${platform}-${test.info().project.name}`); // her own row
    await profileFromTeam(dana, /Nurlanov/, `member-${platform}-${test.info().project.name}`); // another member's
    // Back from Team: the Studio; Back from the Studio: the page under it, drawn again
    await dana.back.press();
    await expect(page.locator('.sheet')).toHaveCount(0);
    await dana.back.press();
    await expect(page.locator('.pane-buried')).toHaveCount(0);
  });
}
