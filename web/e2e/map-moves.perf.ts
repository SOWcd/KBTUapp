// The campus map's moves, counted on the built app with the sheets' config (the same probe on either revision; the
// `map-motion` workflow runs it on main's code and the branch's):
//   xvfb-run -a npx playwright test -c sheet-open.config.ts map-moves --project=iphone-375-dark
// For each move: the frames the page made in the 1.2 s after the tap against a 60 Hz screen's, the CPU 4x slower;
// late: a frame that missed the screen's next refresh. The whole visit is recorded for the eye.
import { test, settled } from './fixtures';
import { MOVES } from './map-moves';

test.use({ video: { mode: 'on', size: { width: 375, height: 812 } } });

for (const m of MOVES) test(`map move: ${m.name}`, async ({ page, open }, info) => {
  await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
  const p = await settled(await open('Ali'));
  await page.bringToFront();
  await m.ready(p);
  await page.evaluate(() => {
    const w = window as unknown as { __gaps: number[]; __stop?: boolean };
    w.__gaps = []; w.__stop = false;
    let last = performance.now();
    const frame = (now: number) => { w.__gaps.push(now - last); last = now; if (!w.__stop) requestAnimationFrame(frame); };
    requestAnimationFrame(frame);
  });
  await m.move(p);
  await page.waitForTimeout(1200);
  const gaps = await page.evaluate(() => { const w = window as unknown as { __gaps: number[]; __stop?: boolean }; w.__stop = true; return w.__gaps.slice(1); });
  const r = { frames: gaps.length, late: gaps.filter((g) => g > 25).length, over33: gaps.filter((g) => g > 33.4).length, worstMs: Math.round(Math.max(0, ...gaps)) };
  console.log(`MAPMOVE ${JSON.stringify({ move: m.name, profile: info.project.name, run: info.repeatEachIndex + 1, ...r })}`);
  await page.waitForTimeout(1500); // the recorder loses its last second
});
