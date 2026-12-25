// A sheet that grows out of what was tapped (ui/rise.ts) stands on that thing from its first frame: the second tap of
// a double tap must not reach what the sheet has there (an event's picture opens the photo viewer), and one Back goes home.
import { test, expect, settled } from './fixtures';

test('an event out of its card: a double tap opens it once, one Back closes it', async ({ open }) => {
  const p = await settled(await open('Ali', { platform: 'ios' })), page = p.page;
  const card = page.locator('.heroes .hit').first();
  const b = (await card.boundingBox())!;
  await page.mouse.dblclick(b.x + b.width / 2, b.y + b.height / 2);
  await expect(page.getByRole('dialog')).toHaveCount(1);
  await page.waitForTimeout(700); // what a second tap opened would be in by now
  await p.back.press();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(card).toBeInViewport();
});
