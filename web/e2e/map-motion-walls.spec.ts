// Review pictures for "a room's name never lies across a wall" (e2e/results/motion/walls/<place>-<theme>.png, in the
// map-motion workflow's film artifacts, main's code beside the branch's): our map where labels ran over walls (the
// opening view of three floors) and the closest zoom on two small rooms whose numbers never showed. Nothing is
// compared: they are looked at. WebKit, as on an iPhone, both themes.
import { test, settled } from './fixtures';
import { toMap } from './map-moves';
import ru from '../src/lib/i18n/ru';

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2 });
const PLACES: { name: string; floor: number; at?: [number, number] }[] = [
  { name: 'f0-open', floor: 0 }, { name: 'f1-open', floor: 1 }, { name: 'f2-open', floor: 2 },
  { name: 'f2-278-closest', floor: 2, at: [0.185, 0.219] }, { name: 'f4-415-closest', floor: 4, at: [0.8085, 0.7892] },
];

for (const pl of PLACES) {
  test(`walls: ${pl.name}`, async ({ open, page }, info) => {
    test.skip(!/^webkit-375-/.test(info.project.name) || !process.env.PW_WS, 'WebKit from the Linux image, both themes');
    await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
    const p = await settled(await open('Ali', { platform: 'ios' }));
    await toMap(p);
    await page.getByRole('group', { name: ru['map.floors'] as string }).first().locator('button').nth(pl.floor).click();
    await page.waitForTimeout(1500);
    if (pl.at) {
      // the plan's picture follows the camera: its box is the plan on screen; the wheel zooms round the pointer up to the closest zoom
      const b = (await page.locator('.first').boundingBox())!;
      await page.mouse.move(b.x + pl.at[0] * b.width, b.y + pl.at[1] * b.height);
      for (let i = 0; i < 12; i++) { await page.mouse.wheel(0, -400); await page.waitForTimeout(150); }
      await page.waitForTimeout(1500);
    }
    await page.screenshot({ path: `e2e/results/motion/walls/${pl.name}-${info.project.metadata.theme as string}.png` });
  });
}
