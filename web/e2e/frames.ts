// The frames a page makes during a move, against a 60 Hz screen: the gaps between its frames for `ms` after `act`.
// late: a frame that missed the screen's next refresh. For the probes run on a slowed CPU (sheet-open.config.ts).
import type { Page } from '@playwright/test';

export type Frames = { frames: number; late: number; over33: number; worstMs: number };

export async function during(page: Page, act: () => Promise<unknown>, ms = 700): Promise<Frames> {
  await page.evaluate(() => {
    const w = window as unknown as { __gaps: number[]; __stop?: boolean };
    w.__gaps = []; w.__stop = false;
    let last = performance.now();
    const frame = (now: number) => { w.__gaps.push(now - last); last = now; if (!w.__stop) requestAnimationFrame(frame); };
    requestAnimationFrame(frame);
  });
  await act();
  await page.waitForTimeout(ms);
  const gaps = await page.evaluate(() => { const w = window as unknown as { __gaps: number[]; __stop?: boolean }; w.__stop = true; return w.__gaps.slice(1); });
  return { frames: gaps.length, late: gaps.filter((g) => g > 25).length, over33: gaps.filter((g) => g > 33.4).length, worstMs: Math.round(Math.max(0, ...gaps) * 10) / 10 };
}
