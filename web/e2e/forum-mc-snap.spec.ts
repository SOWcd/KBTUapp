// The Minecraft server's place in the Forum (src/screens/forum/Smp, FORUM_MC=1; qa.py --forum-mc seeds three builds)
// for a person to look at, at 375 px in both themes: the way in from the Forum, the builds' own feed, a build as the
// whole screen, the writing window with its coordinates. Review pictures only (e2e/results/ux: looked at, never
// compared, never committed). Checks what it promises: one tap in from the Forum and from the server's event, the
// builds stay out of the whole feed, a paste from the game fills the coordinates and the world, a build without
// coordinates is not sent, and mine stands in its place at once.
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;
test.use({ qaArgs: ['--forum-mc'], viewport: { width: 375, height: 812 }, deviceScaleFactor: 2 });

const saver = (p: Phone, theme: string) => async (step: string) => {
  await p.page.clock.fastForward(3000);
  await p.look(`builds ${step}`);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/forum-mc-${step}-375-${theme}.png`, animations: 'disabled' });
};

test('one tap from the Forum: the builds, a build with its answers, a new one with its coordinates', async ({ open }, info) => {
  const p = await settled(await open('Ali')), page = p.page, save = saver(p, info.project.metadata.theme as string);
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-post="1"]')).toBeVisible();
  // those who do not play are not flooded: no build in the whole feed, one quiet row instead
  await expect(page.locator('[data-post="11"]')).toHaveCount(0);
  const row = page.getByRole('button', { name: new RegExp(s('forumb.mc.row')) });
  await expect(row).toBeVisible();
  await save('way-in');

  await row.click();
  const smp = page.getByRole('dialog', { name: 'KBTU SMP', exact: true });
  await expect(smp.locator('[data-post]')).toHaveCount(3);
  const copy = smp.locator('[data-post="11"]').getByRole('button', { name: new RegExp(s('forumb.mc.copy')) });
  await expect(copy).toContainText('120 64 -340');
  await expect(smp.locator('[data-post="11"] article')).not.toContainText('KBTU SMP · X'); // the head line is the chip, not words
  await expect(smp.locator('[data-post="13"]')).toContainText(s('forumb.mc.nether'));
  await save('feed');

  // a build becomes the screen, as any post does
  await smp.locator('[data-post="11"] .open').click({ position: { x: 200, y: 22 } });
  const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true });
  await expect(thread.getByText('The glass roof is so good at sunset')).toBeVisible();
  await save('post');
  await p.back.press();
  await expect(thread).toHaveCount(0);

  // a new one: the coordinates first; without them Send says so and keeps the words
  await smp.getByRole('button', { name: s('forumb.mc.share'), exact: true }).click();
  const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
  const at = write.getByRole('textbox', { name: s('forumb.mc.spot'), exact: true }), box = write.getByRole('textbox', { name: s('fc.ph') });
  await expect(at).toBeFocused();
  await box.fill('A lighthouse on the north shore, the lamp is on every night');
  await write.getByRole('button', { name: s('fc.post'), exact: true }).click();
  await expect(write.getByText(s('forumb.mc.spotHint'))).toBeVisible();
  await expect(box).toHaveValue(/lighthouse/);
  // the game's own copy of where I stand names the world too
  await at.fill('/execute in minecraft:the_nether run tp @s 12.50 70.00 -8.30 90.00 0.00');
  await expect(write.getByRole('radio', { name: s('forumb.mc.nether'), exact: true })).toHaveAttribute('aria-checked', 'true');
  await at.fill('-212 70 1045');
  await write.getByRole('radio', { name: s('forumb.mc.overworld'), exact: true }).click();
  await expect(write.getByText(s('forumb.mc.spotHint'))).toHaveCount(0);
  await save('write');
  await write.getByRole('button', { name: s('fc.post'), exact: true }).click();
  await expect(write).toHaveCount(0);
  const mine = smp.locator('[data-post] article', { hasText: 'lighthouse' });
  await expect(mine).toContainText('-212 70 1045');
  await expect(smp.locator('[data-post]')).toHaveCount(4);
  await save('sent');
  // and it stays out of the whole feed
  await p.back.press();
  await expect(smp).toHaveCount(0);
  await expect(page.locator('[data-post] article', { hasText: 'lighthouse' })).toHaveCount(0);
});

test('one tap from the server\'s event', async ({ open, qa }, info) => {
  qa.sql("UPDATE events SET title = 'KBTU SMP', place = 'Minecraft', place_url = NULL, external_url = 'https://kbtu.sow.kz/?startapp=mc' WHERE id = 1;");
  const p = await open('Ali', { path: '/?startapp=ev_1' }), page = p.page;
  const builds = page.getByRole('button', { name: s('forumb.mc.row'), exact: true });
  await builds.scrollIntoViewIfNeeded();
  await saver(p, info.project.metadata.theme as string)('event');
  await builds.click();
  await expect(page.getByRole('dialog', { name: 'KBTU SMP', exact: true }).locator('[data-post]')).toHaveCount(3);
});
