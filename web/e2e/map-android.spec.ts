// How the campus map opens (the `android` project's CI part, in an iPhone 13's window): the CPU 4x slower, the map warmed
// as it is a few seconds after the app starts. For the first open and two more: the tap to the panel, the frames drawn
// and the longest gap between two during the iris (560 ms), the main thread blocked then (long tasks past 50 ms), the
// tap to the plan's tiles. The numbers go to the job summary, to compare a change before and after.
import { appendFileSync } from 'node:fs';
import { devices } from '@playwright/test';
import { test, expect } from './fixtures';

const { defaultBrowserType: _browser, ...iphone } = devices['iPhone 13'];
test.use({ ...iphone, viewport: { width: 390, height: 844 } });

type Run = { panel: number; frames: number; gap: number; longest: number; blocked: number; drawn: number };

for (const n of [1, 2, 3]) test(`the map's opening ${n}`, async ({ page, open }) => {
  const p = await open('Ali');
  await page.waitForTimeout(12_000); // the tabs built, the map warmed (lib/state/tabs.svelte.ts)
  const cdp = await page.context().newCDPSession(page);
  await page.evaluate(() => {
    const w = window as unknown as { __long: number[][] };
    w.__long = [];
    new PerformanceObserver((l) => { for (const e of l.getEntries()) w.__long.push([e.startTime, e.duration]); }).observe({ type: 'longtask' });
  });
  const btn = page.locator('[data-map] button:visible, button.mapb:visible').first();
  await expect(btn).toBeVisible();
  const runs: Run[] = [];
  for (let i = 0; i < 3; i++) {
    const prof = n === 1 && i < 2;
    if (prof) { await cdp.send('Profiler.enable'); await cdp.send('Profiler.setSamplingInterval', { interval: 500 }); await cdp.send('Profiler.start'); }
    runs.push(await btn.evaluate(async (b: HTMLElement) => {
      performance.clearMarks('map-drawn');
      const t0 = performance.now(), at: number[] = [];
      let shown = 0;
      b.click();
      await new Promise<void>((done) => {
        const f = () => {
          const now = performance.now();
          if (!shown && document.querySelector('.panel > .stage')) shown = now;
          if (shown && now <= shown + 600) at.push(now);
          if (now - t0 > 2500) done(); else requestAnimationFrame(f);
        };
        requestAnimationFrame(f);
      });
      await new Promise((r) => setTimeout(r, 100));
      const long = (window as unknown as { __long: number[][] }).__long.filter(([s]) => s >= t0 - 5 && s <= shown + 600).map(([, d]) => d);
      return { panel: shown - t0, frames: at.length, gap: Math.max(...at.slice(1).map((x, j) => x - at[j])), longest: Math.max(0, ...long),
        blocked: long.reduce((s, d) => s + d - 50, 0), drawn: (performance.getEntriesByName('map-drawn')[0]?.startTime ?? NaN) - t0 };
    }));
    if (prof) { // TEMP: where the time goes
      const { profile } = await cdp.send('Profiler.stop') as any;
      const self = new Map<number, number>(); profile.samples.forEach((id: number, j: number) => self.set(id, (self.get(id) ?? 0) + profile.timeDeltas[j] / 1000));
      const by = new Map<string, number>(), tot = new Map<string, number>();
      const node = new Map<number, any>(profile.nodes.map((x: any) => [x.id, x]));
      const name = (x: any) => `${x.callFrame.functionName || '(anon)'} ${x.callFrame.url.split('/').pop()}:${x.callFrame.lineNumber + 1}`;
      const walk = (x: any, seen: Set<string>): number => {
        const k = name(x), inside = seen.has(k), s2 = new Set(seen).add(k);
        let t = self.get(x.id) ?? 0; by.set(k, (by.get(k) ?? 0) + t);
        for (const c of x.children ?? []) t += walk(node.get(c), s2);
        if (!inside) tot.set(k, (tot.get(k) ?? 0) + t);
        return t;
      };
      walk(profile.nodes[0], new Set());
      const top = (m: Map<string, number>) => [...m].sort((a, b) => b[1] - a[1]).slice(0, 45).map(([k, v]) => `${v.toFixed(0)} ${k}`).join('\n');
      console.log(`PROFILE open ${i}\nSELF\n${top(by)}\nTOTAL\n${top(tot)}`);
    }
    await p.back.press();
    await expect(page.locator('.panel > .stage')).toHaveCount(0);
    await page.waitForTimeout(1500);
  }
  const line = (r: Run) => `panel ${Math.round(r.panel)} · frames ${r.frames} · worst gap ${Math.round(r.gap)} · longest task ${Math.round(r.longest)} · blocked ${Math.round(r.blocked)} · tiles ${Math.round(r.drawn)}`;
  const text = `**Map opening ${n}, iPhone 13 window, CPU 4x (ms)** · first: ${line(runs[0])} · then: ${line(runs[1])} / ${line(runs[2])}`;
  console.log(text);
  if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, `${text}\n\n`);
});
