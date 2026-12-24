// The campus map's moves as films, for a person to step through (e2e/results/motion/film/<move>-<theme>[-<calm>]/NN.png;
// the `map-motion` workflow's artifact, main's code beside the branch's): the page's clock and every animation stand
// still and are stepped 40 ms at a time, one picture a step (e2e/film.ts). WebKit, as on an iPhone, both themes; four
// of the moves once more with reduced motion and under power saving. Nothing is compared: a film is looked at.
import { test, settled } from './fixtures';
import { held } from './film';
import { MOVES } from './map-moves';

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2 });
const STEP = 40, FRAMES = 26;
const CALM = ['a-open', 'c-floor-rail', 'e-search-open', 'h-room-found'];

for (const calm of ['', 'reduce', 'lowfx'] as const) for (const m of MOVES) {
  if (calm && !CALM.includes(m.name)) continue;
  test(`film: ${m.name}${calm && ' ' + calm}`, async ({ open, page }, info) => {
    test.skip(!/^webkit-375-/.test(info.project.name) || !process.env.PW_WS || (!!calm && info.project.name !== 'webkit-375-dark'), 'WebKit from the Linux image, a film a theme');
    test.slow();
    await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
    const p = await settled(await open('Ali', { platform: 'ios' }));
    if (calm === 'reduce') await page.emulateMedia({ reducedMotion: 'reduce' });
    await m.ready(p);
    if (calm === 'lowfx') await page.evaluate(() => document.documentElement.classList.add('lowfx'));
    const step = await held(page);
    await m.move(p);
    const dir = `e2e/results/motion/film/${m.name}-${info.project.metadata.theme as string}${calm && '-' + calm}`;
    for (let i = 0; i < FRAMES; i++) {
      await page.screenshot({ path: `${dir}/${String(i).padStart(2, '0')}.png`, scale: 'css' });
      await step(STEP);
    }
  });
}
