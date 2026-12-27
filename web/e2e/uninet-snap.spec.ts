// The timetable asked for, and the finals in their days: a student with no timetable (Bota) sees one row that adds it,
// on the Afisha and in My week, and its sheet's big button opens the portal's timetable; one with a timetable (Ali) is
// never asked; "Finals" is there only after week 15, to the last exam. Pictures at 375 and 320 px for a person to look
// at (e2e/results/ux, CI's artifact `ux-*`: never compared, never committed).
import { mkdirSync } from 'node:fs';
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/ux';
const SCHEDULE = 'https://uninet.kbtu.kz/student/schedule', FINALS = 'https://uninet.kbtu.kz/student/exam-schedule';

for (const [width, height] of [[375, 812], [320, 640]] as const) for (const who of ['Bota', 'Ali'] as const) test(`timetable and finals, ${who}, ${width}`, async ({ open }, info) => {
  const p = await settled(await open(who, { path: '/?startapp=sched' }));
  const page = p.page, has = who === 'Ali', tag = has ? 'has' : 'none';
  await page.setViewportSize({ width, height });
  const shot = async (which: string) => {
    await page.clock.fastForward(3000);
    await p.look(`${width} ${tag} ${which}`);
    if (process.env.PW_WS) { mkdirSync(OUT, { recursive: true }); await page.screenshot({ path: `${OUT}/${width}-uninet-${tag}-${which}-${info.project.metadata.theme}.png`, animations: 'disabled' }); }
  };
  // where a link would go, whichever way out the page has (Telegram's or the browser's)
  await page.evaluate(() => {
    const w = window as unknown as { went: string[]; Telegram?: { WebApp?: { openLink?: (u: string) => void } } };
    w.went = []; window.open = ((u: string) => { w.went.push(u); return null; }) as typeof window.open;
    if (w.Telegram?.WebApp) w.Telegram.WebApp.openLink = (u) => { w.went.push(u); };
  });
  const went = () => page.evaluate(() => (window as unknown as { went: string[] }).went);
  const add = { name: ru['sched.cardTitle'] }, finals = { name: ru['uni.finals'] };

  // My week: no "Timetable on Uninet", no finals before their days; with no timetable its one row adds it
  const week = page.getByRole('dialog', { name: ru['sched.weekTitle'] });
  await expect(week).toBeVisible();
  await expect(week.getByRole('button', finals)).toHaveCount(0);
  await expect(week.getByRole('button', add)).toHaveCount(has ? 0 : 1);
  await expect(week.getByRole('button', { name: ru['sched.update'] })).toHaveCount(has ? 1 : 0); // never two asks in one place
  await shot('week');
  if (!has) {
    // one tap shows the way, its big button opens the portal's timetable
    await week.getByRole('button', add).click();
    const how = page.getByRole('dialog', { name: ru['sched.howTitle'] });
    await how.getByRole('button', { name: ru['sched.portal'] }).click();
    expect(await went()).toEqual([SCHEDULE]);
    await shot('howto');
    await p.back.press();
    await expect(how).toBeHidden();
  }
  await p.back.press();
  await expect(week).toBeHidden();

  // the Afisha: the row under the cards until the timetable is in
  await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['tab.afisha'], exact: true }).click();
  const mine = page.locator('.t26');
  await expect(mine.getByRole('button', add)).toHaveCount(has ? 0 : 1);
  await expect(mine.getByRole('button', finals)).toHaveCount(0);
  if (!has) await mine.getByRole('button', add).scrollIntoViewIfNeeded();
  await shot('afisha');

  // week 15 is over, the exams are on: the finals, one tap
  await page.clock.setSystemTime(new Date('2026-12-23T10:00:00+05:00'));
  await page.clock.fastForward(120_000); // the screen's own minute ticks to the new day
  await expect(mine.getByRole('button', finals)).toBeVisible();
  await expect(mine.getByRole('button', add)).toHaveCount(has ? 0 : 1);
  await mine.getByRole('button', finals).scrollIntoViewIfNeeded();
  await shot('exams');
  await mine.getByRole('button', finals).click();
  expect((await went()).at(-1)).toBe(FINALS);
});
