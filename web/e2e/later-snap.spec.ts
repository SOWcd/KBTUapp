// The policy screen's "Later" (screens/ConsentGate.svelte): what it says and that it opens the app. Pictures at 375 and 320 px
// for a person to look at (e2e/results/ux, CI's artifact `ux-*`: never compared, never committed).
import { mkdirSync } from 'node:fs';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/ux', s = (k: keyof typeof ru) => ru[k] as string;
for (const [width, height] of [[375, 812], [320, 568]] as const) test(`the policy screen, Later, ${width}`, async ({ page, qa, open }, info) => {
  qa.sql("UPDATE users SET policy_version = '2025-01-01' WHERE id = 2; UPDATE students SET consent_version = '2025-01-01' WHERE user_id = 2;");
  await page.setViewportSize({ width, height });
  const ali = await open('Ali');
  const gate = page.getByRole('dialog', { name: s('consent.title') });
  await expect(gate.getByText(s('consent.laterNote'))).toBeInViewport({ ratio: 1 });
  // both links whole, side by side or one under the other, clear of the button
  for (const k of ['set.policy', 'login.terms'] as const) {
    const link = gate.getByRole('button', { name: s(k).replace(/\u00ad/g, '') }), b = (await link.boundingBox())!, ok = (await gate.getByRole('button', { name: s('consent.ok') }).boundingBox())!;
    expect(b.x, k).toBeGreaterThanOrEqual(0); expect(b.x + b.width, k).toBeLessThanOrEqual(width); expect(b.y + b.height, k).toBeLessThanOrEqual(ok.y);
  }
  await page.clock.fastForward(3000);
  await ali.look(`${width} policy later`);
  if (process.env.PW_WS) { mkdirSync(OUT, { recursive: true }); await page.screenshot({ path: `${OUT}/${width}-policy-later-${info.project.metadata.theme}.png`, animations: 'disabled' }); }
  await gate.getByRole('button', { name: s('consent.later'), exact: true }).click();
  await page.clock.fastForward(2000);
  await expect(gate).toHaveCount(0);
});
