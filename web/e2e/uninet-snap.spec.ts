// One tap to Uninet (ui/UninetRows.svelte): the finals and the timetable, in My week and on Afisha's exam card. Pictures at
// 375 and 320 px for a person to look at (e2e/results/ux, CI's artifact `ux-*`: never compared, never committed).
import { mkdirSync } from 'node:fs';
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/ux';
const PAGES = [['uni.finals', 'https://uninet.kbtu.kz/student/exam-schedule'], ['uni.schedule', 'https://uninet.kbtu.kz/student/schedule']] as const;

for (const [width, height] of [[375, 812], [320, 640]] as const) test(`one tap to Uninet, ${width}`, async ({ open }, info) => {
  const p = await settled(await open('Ali', { path: '/?startapp=sched' }));
  const page = p.page;
  await page.setViewportSize({ width, height });
  const shot = async (which: string) => {
    await page.clock.fastForward(3000);
    await p.look(`${width} uninet ${which}`);
    if (process.env.PW_WS) { mkdirSync(OUT, { recursive: true }); await page.screenshot({ path: `${OUT}/${width}-uninet-${which}-${info.project.metadata.theme}.png`, animations: 'disabled' }); }
  };
  // where a link would go, whichever way out the page has (Telegram's or the browser's)
  await page.evaluate(() => {
    const w = window as unknown as { went: string[]; Telegram?: { WebApp?: { openLink?: (u: string) => void } } };
    w.went = []; window.open = ((u: string) => { w.went.push(u); return null; }) as typeof window.open;
    if (w.Telegram?.WebApp) w.Telegram.WebApp.openLink = (u) => { w.went.push(u); };
  });
  const week = page.getByRole('dialog', { name: ru['sched.weekTitle'] });
  for (const [k] of PAGES) await week.getByRole('button', { name: ru[k] }).click();
  expect(await page.evaluate(() => (window as unknown as { went: string[] }).went)).toEqual(PAGES.map(([, u]) => u));
  await shot('week');
  // in the exam season the same two rows stand on Afisha's exam card
  await p.back.press();
  await expect(week).toBeHidden();
  await page.clock.setSystemTime(new Date('2026-12-23T10:00:00+05:00'));
  await page.clock.fastForward(120_000); // the screen's own minute ticks to the new day
  await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['tab.afisha'], exact: true }).click();
  const card = page.locator('.mine.exam');
  await expect(card.getByRole('button', { name: ru['uni.finals'] })).toBeVisible();
  await card.scrollIntoViewIfNeeded();
  await shot('exams');
});
