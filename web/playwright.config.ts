// End-to-end: the real app (web/dist) on a real server (server/tools/qa.py, a fresh seeded database per test) in
// iPhone-sized windows, both themes, WebKit and Chromium. `npm run e2e` builds first; e2e/fixtures.ts has the harness,
// e2e/README.md how to run it, the screen snapshots and the a11y check (snap-* projects, e2e/snap.spec.ts, e2e/a11y.spec.ts).
import { defineConfig, devices } from '@playwright/test';

const phones = [
  { name: '375', viewport: { width: 375, height: 812 } },
  { name: '320', viewport: { width: 320, height: 568 } },
];
const browsers = [
  { name: 'webkit', device: devices['iPhone 13'] },
  { name: 'chromium', device: devices['Pixel 7'] },
];
const themes = ['dark', 'light'] as const;
// the snapshots' clock: Wednesday 25 Nov 2026, 10:00 in Almaty (qa.py --now)
const SNAP_AT = 1795582800;
// PW_WS: the browser in Playwright's Linux image (e2e/linux.sh); the app's servers stay on this machine, reached through it
const remote = process.env.PW_WS ? { wsEndpoint: process.env.PW_WS, exposeNetwork: '<loopback>' } : undefined;

export default defineConfig({
  testDir: './e2e',
  outputDir: './e2e/results',
  timeout: 90_000,
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 4 : undefined,
  reporter: process.env.CI ? [['github'], ['list'], ['html', { open: 'never', outputFolder: 'e2e/report' }]] : [['list'], ['html', { open: 'never', outputFolder: 'e2e/report' }]],
  snapshotPathTemplate: '{testDir}/snapshots/{arg}-{projectName}{ext}', // one Linux browser makes them: no platform suffix
  // 300 px is 0.1% of a screen: a crest's antialiasing wobbles by ~250, a real slip moves thousands
  expect: { timeout: 10_000, toHaveScreenshot: { maxDiffPixels: 300, threshold: 0.2, animations: 'disabled', caret: 'hide' } },
  use: {
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    reducedMotion: 'no-preference', // animations run, as on a phone
    serviceWorkers: 'block',
    connectOptions: remote,
  },
  projects: [
  // every flow in every browser, phone size and theme: 8 projects
  ...browsers.flatMap((b) => phones.flatMap((p) => themes.map((theme) => ({
    name: `${b.name}-${p.name}-${theme}`,
    testIgnore: [/(snap|a11y|android|desktop|wide|brand|smp-shots|kit|join|install-pages|standalone-launch|launch-mark|iphone-fill|gate-seam|map-versions|start-seam)\.spec\.ts$/,
      // films that would only skip here: each skip still starts its own server first
      ...(b.name === 'chromium' ? [/((forum|map)-motion|launch-fade)\.spec\.ts$/] : []),
      ...(process.env.ASSISTANT_MOTION ? [] : [/assistant-(motion|reel)\.spec\.ts$/]), ...(process.env.PROFILE_MOTION ? [] : [/profile-motion\.spec\.ts$/]), ...(process.env.MENU_MOTION ? [] : [/menu-open-motion\.spec\.ts$/]), ...(process.env.GPAQUEST_MOTION ? [] : [/gpaquest-motion\.spec\.ts$/]), ...(process.env.ANTHEM_MOTION ? [] : [/anthem-motion\.spec\.ts$/]), ...(process.env.SHELL_MOTION ? [] : [/(shell|tabs)-motion\.spec\.ts$/])],
    use: {
      ...b.device,
      browserName: b.device.defaultBrowserType,
      viewport: p.viewport,
      colorScheme: theme,
      // a real phone's touch screen; the device's own user agent stays (iPhone / Android)
      hasTouch: true,
      isMobile: b.name === 'chromium', // WebKit has no isMobile
    },
    metadata: { theme },
  })))),
  // The real splash handoff, every frame, with an iPhone's user agent, a stale JS height and nonzero safe areas.
  // Chromium: WebKit drops the __Host- session cookie on plain-http 127.0.0.1, so it never gets past the entrance.
  ...themes.flatMap((theme) => phones.map((phone) => ({
    name: `standalone-${phone.name}-${theme}`,
    testMatch: /(standalone-launch|launch-mark|afisha-layout|iphone-fill|gate-seam|map-versions|start-seam)\.spec\.ts$/,
    use: { ...devices['iPhone 13'], browserName: 'chromium' as const, isMobile: false,
      viewport: phone.viewport, colorScheme: theme, hasTouch: true },
    metadata: { theme },
  }))),
  // the key screens' pictures: Chromium at 375x812, motion reduced, on the fixed clock
  ...themes.map((theme) => ({
    name: `snap-${theme}`,
    testMatch: /(snap|a11y)\.spec\.ts$/, // and the a11y check, on the same screens and clock
    use: {
      ...devices['Pixel 7'],
      viewport: phones[0].viewport,
      deviceScaleFactor: 1, // light pictures in the repo; the bugs they catch are bigger than a pixel
      colorScheme: theme,
      hasTouch: true,
      reducedMotion: 'reduce' as const,
    },
    metadata: { theme, now: SNAP_AT },
  })),
  // the design system's /kit as pictures (e2e/kit.spec.ts): Chromium, each test sets its width (375, 430) and theme;
  // and the volunteers' page /join (e2e/join.spec.ts)
  {
    name: 'kit',
    testMatch: /(kit|join|install-pages)\.spec\.ts$/,
    use: { ...devices['Pixel 7'], deviceScaleFactor: 1, hasTouch: true, reducedMotion: 'reduce' as const },
  },
  // Telegram on Android (e2e/android.spec.ts, issue #71): its launch and user agent (performance class AVERAGE), the
  // most common Android width, the CPU 4x slower (a mid phone); the numbers go to the job summary
  {
    name: 'android',
    testMatch: /(android|member-profile)\.spec\.ts$/,
    use: {
      ...devices['Pixel 7'],
      userAgent: 'Mozilla/5.0 (Linux; Android 14; SM-A356E Build/UP1A.231005.007; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.6778.135 Mobile Safari/537.36 Telegram-Android/11.5.3 (Samsung SM-A356E; Android 14; SDK 34; AVERAGE)',
      viewport: { width: 360, height: 800 },
      colorScheme: 'dark' as const,
      hasTouch: true,
    },
    metadata: { theme: 'dark', platform: 'android', cpu: 4 },
  },
  // Telegram Desktop (e2e/desktop.spec.ts): its platform, its Mini App window's size, a mouse; pictures on the fixed clock
  {
    name: 'desktop',
    testMatch: /desktop\.spec\.ts$/,
    use: {
      ...devices['Desktop Chrome'],
      viewport: { width: 384, height: 640 },
      deviceScaleFactor: 1,
      colorScheme: 'dark' as const,
      reducedMotion: 'reduce' as const,
    },
    metadata: { theme: 'dark', platform: 'tdesktop', now: SNAP_AT },
  },
  // a computer's window (e2e/wide.spec.ts; the snapshots workflow's artifact `wide`): Telegram Desktop's launch, each test
  // sets its own size; pictures for a person to look at, nothing compared
  {
    name: 'wide',
    testMatch: /wide\.spec\.ts$/,
    use: { ...devices['Desktop Chrome'], deviceScaleFactor: 1, colorScheme: 'dark' as const, reducedMotion: 'reduce' as const },
    metadata: { theme: 'dark', platform: 'tdesktop', now: SNAP_AT },
  },
  // the creator's slides' three looks as pictures (e2e/smp-shots.spec.ts; .github/workflows/smp.yml), each test sets its own size
  {
    name: 'smp',
    testMatch: /smp-shots\.spec\.ts$/,
    use: { ...devices['Desktop Chrome'], deviceScaleFactor: 1, locale: 'ru-RU', colorScheme: 'dark' as const, reducedMotion: 'reduce' as const },
    metadata: { theme: 'dark' },
  },
  // a client's build (e2e/brand.spec.ts; .github/workflows/brand.yml builds it with BRAND=unorta and the KBTU-only areas
  // off): the same checks, and its screens as pictures a person looks at, 390 px at 2x
  ...themes.map((theme) => ({
    name: `brand-${theme}`,
    testMatch: /brand\.spec\.ts$/,
    use: {
      ...devices['Pixel 7'],
      viewport: { width: 390, height: 844 },
      deviceScaleFactor: 2,
      locale: 'ru-RU', // the entrance outside Telegram takes the browser's language
      colorScheme: theme,
      hasTouch: true,
      reducedMotion: 'reduce' as const,
    },
    metadata: { theme, now: SNAP_AT },
  })),
  ],
});
