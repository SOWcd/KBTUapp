// The creator's slides at /smp (src/screens/smp/Deck.svelte): his alone. Anyone else gets the app there, as at any
// unknown address, and the server refuses them the numbers.
import { test, expect } from './fixtures';

test('the slides at /smp open for the creator alone and page by the keys', async ({ open, qa }) => {
  const ali = await open('Ali', { path: '/smp' });
  ali.allow(/\/api\/smp 404$/); ali.allow(/status of 404 \(Not Found\)$/);
  await expect(ali.page.locator('nav.nav')).toBeVisible();
  await expect(ali.page.locator('main.deck')).toHaveCount(0);

  qa.sql('UPDATE users SET is_founder = 1 WHERE id = 1');
  const dana = await open('Dana', { path: '/smp?v=b' }), page = dana.page;
  await expect(page.locator('main.deck')).toHaveAttribute('data-v', 'b');
  await expect(page.locator('nav.nav')).toHaveCount(0);
  await expect(page.locator('section.on')).toContainText('KBTU App');
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('section.on .eye b')).toHaveText('01');
  await page.keyboard.press('End');
  await page.keyboard.press('PageUp');
  await expect(page.locator('section.on .eye b')).toHaveText('04');
  await dana.look('slides');
});
