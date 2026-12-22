// /kit (web/src/ds/kit/Kit.svelte): every design-system component in every state, as one picture per theme at 375 and
// 430 px (the `kit` project: Chromium from Playwright's Linux image, motion reduced). A component that drifts from its
// tokens changes its picture. The page is also checked for colour contrast (axe), as DESIGN.md's ratios promise.
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from './fixtures';

for (const theme of ['dark', 'light'] as const) {
  for (const width of [375, 430]) {
    test(`kit ${theme} ${width}`, async ({ page, qa }) => {
      await page.setViewportSize({ width, height: 812 });
      await page.addInitScript(() => { const w = window as any; w.__f = []; for (const t of ['focusin', 'focusout', 'click', 'pointerdown']) document.addEventListener(t, (e) => w.__f.push(`${t} ${(e.target as Element)?.tagName}.${(e.target as Element)?.className}`.slice(0, 70)), true);
        const f = HTMLElement.prototype.focus; HTMLElement.prototype.focus = function (o) { const c = getComputedStyle(this); w.__f.push(`CALL ${this.tagName}.${this.className} conn=${this.isConnected} vis=${c.visibility} disp=${c.display} sty=${this.getAttribute('style')} up=${(() => { const a = []; for (let e = this.parentElement; e && a.length < 4; e = e.parentElement) a.push(`${e.className}:${getComputedStyle(e).visibility}:${e.getAttribute('style')}`); return a.join(' / '); })()} ${new Error().stack?.split('\n').slice(2, 4).join('|')}`.slice(0, 900)); f.call(this, o); w.__f.push(`DONE active=${document.activeElement?.className}`); }; });
      await page.goto(`${qa.url}/kit?theme=${theme}`);
      const kit = page.locator('.kit');
      await expect(kit).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      await page.waitForFunction(() => [...document.images].every((i) => i.complete && i.naturalWidth > 0));
      await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());

      const axe = await new AxeBuilder({ page }).withRules(['color-contrast']).analyze();
      expect(axe.violations.flatMap((v) => v.nodes.map((n) => `${n.target.join(' ')}: ${n.failureSummary}`))).toEqual([]);
      await page.bringToFront(); // axe finishes in a blank page of its own, which takes the window's focus

      // the whole page in one picture: the window as tall as the kit, so nothing scrolls
      const height = await kit.evaluate((e) => e.scrollHeight);
      await page.setViewportSize({ width, height });
      const trigger = kit.locator('.frame.menu').getByRole('button', { name: 'Layers' });
      await trigger.click();
      await page.getByRole('menuitemradio', { name: 'New', exact: true }).waitFor();
      await page.waitForTimeout(500);
      console.log('DIAG', theme, width, JSON.stringify(await page.evaluate(() => {
        const it = document.querySelector<HTMLElement>('[role=menuitemradio][aria-checked=true]')!;
        const chain = []; for (let e: HTMLElement | null = it; e && chain.length < 5; e = e.parentElement) { const c = getComputedStyle(e); chain.push(`${e.tagName}.${e.className} vis=${c.visibility} disp=${c.display} inert=${e.inert} style=${e.getAttribute('style')}`); }
        const log = (window as any).__f; it.focus(); return { log, after: document.activeElement === it, connected: it.isConnected, chain };
      })));
      await expect(page.getByRole('menuitemradio', { name: 'New', exact: true })).toBeFocused();
      await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
      await expect(page).toHaveScreenshot(`kit-${theme}-${width}.png`, { maxDiffPixels: 600 });
      await page.keyboard.press('Escape');
      await expect(page.getByRole('menu')).toHaveCount(0);
      await expect(trigger).toBeFocused();
    });
  }
}
