// The map's floors changing in real time, for a person to look at (e2e/results/motion/map/floors-<project>.webm; the
// `map-motion` workflow's film artifact): floor 1 to 2 to 3 and back to 1 on the rail, a second at rest between, a
// phone in Russian. Its own file: a recording is a setting of the whole file. Only where MAP_REEL is set.
import { test, settled } from './fixtures';
import { toMap } from './map-moves';
import ru from '../src/lib/i18n/ru';

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
test('reel: floor 1, 2, 3 and back to 1', async ({ open, page }, info) => {
  test.skip(!process.env.MAP_REEL || !process.env.PW_WS || !/^webkit-375-(dark|light)$/.test(info.project.name), 'a recording, WebKit');
  test.setTimeout(120_000);
  await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
  const p = await settled(await open('Ali', { platform: 'ios' }));
  await toMap(p);
  const rail = page.getByRole('group', { name: ru['map.floors'] as string }).first().locator('button');
  await page.waitForTimeout(1000);
  for (const n of [2, 3, 1]) { await rail.nth(n).click(); await page.waitForTimeout(1600); }
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/motion/map/floors-${info.project.name}.webm`);
});
