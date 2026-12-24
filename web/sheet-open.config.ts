// Explicit benchmark, outside the normal suite: build either revision, then run this same probe against it.
// QA_PYTHON=../server/.venv/bin/python xvfb-run -a npx playwright test -c sheet-open.config.ts
// iPhone is Chromium device emulation here: WebKit cannot apply CDP's 4x CPU throttle.
import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e', testMatch: /\.perf\.ts$/, outputDir: './e2e/results/sheet-open',
  workers: 1, repeatEach: 5, retries: 0, timeout: 90_000,
  reporter: [['list'], ['json', { outputFile: 'e2e/results/sheet-open.json' }]],
  use: { browserName: 'chromium', headless: false, serviceWorkers: 'block', reducedMotion: 'no-preference' },
  projects: [...[
    { name: 'android', device: devices['Pixel 7'], platform: 'android' },
    { name: 'iphone', device: devices['iPhone 13'], platform: 'ios' },
  ].flatMap(({ name, device, platform }) => [375, 320].flatMap((width) => (['dark', 'light'] as const).map((theme) => ({
    name: `${name}-${width}-${theme}`,
    use: { ...device, browserName: 'chromium' as const, viewport: { width, height: width === 375 ? 812 : 568 }, colorScheme: theme },
    metadata: { theme, platform, cpu: 4 },
  })))),
    // a recording in an iPhone's own engine (e2e/menu.perf.ts, REC=1): no CPU throttle there, nothing is measured
    ...(['dark', 'light'] as const).map((theme) => ({ name: `webkit-375-${theme}`,
      use: { ...devices['iPhone 13'], browserName: 'webkit' as const, viewport: { width: 375, height: 812 }, colorScheme: theme },
      metadata: { theme, platform: 'ios' } })),
  ],
});
