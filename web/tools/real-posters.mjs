#!/usr/bin/env node
// Screens on real event posters (owner, Nov 28: drawn SVG posters hid what real bright or busy ones do to the Afisha's
// hero). qa.py --covers DIR seeds one published event per picture, stored as an upload is; this takes, at 375 px in
// dark and light, per poster: the Afisha's first screen with the hero wearing it, and that event's sheet.
//
//   cd web && npm run build && node tools/real-posters.mjs --covers <dir> [--out <dir>]
//
// Needs web/dist and the server's Python (server/.venv, or QA_PYTHON) like the e2e (e2e/fixtures.ts), and Playwright's
// Chromium (`npx playwright install chromium`), or PW_WS: a Playwright server's browser (e2e/linux.sh starts one).
// No baselines, nothing compared: a person (a designer) looks at the PNGs. Never commit the posters or the shots.
import { chromium } from '@playwright/test';
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const { values: arg } = parseArgs({ options: { covers: { type: 'string' }, out: { type: 'string' } } });
if (!arg.covers) { console.error('usage: node tools/real-posters.mjs --covers <dir> [--out <dir>]'); process.exit(2); }
const WEB = resolve(import.meta.dirname, '..');
const SERVER = resolve(WEB, '../server');
const PYTHON = process.env.QA_PYTHON || (existsSync(join(SERVER, '.venv/bin/python')) ? join(SERVER, '.venv/bin/python') : 'python3');
const OUT = resolve(arg.out ?? join(WEB, 'e2e/results/real-posters'));
const WIDTH = 430, HEIGHT = 932; // TEMP hero-dec9: the two hero looks at 430 dark

const freePort = () => new Promise((ok, fail) => {
  const s = createServer();
  s.on('error', fail);
  s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => ok(p)); });
});

/** qa.py with the posters, on a free port and its own temp database; Ali's signed link once it answers */
async function startQa() {
  const port = await freePort();
  const dir = mkdtempSync(join(tmpdir(), 'kbtu-posters-'));
  const proc = spawn(PYTHON, ['tools/qa.py', '--port', String(port), '--db', join(dir, 'qa.db'), '--covers', resolve(arg.covers)], {
    cwd: SERVER, env: { ...process.env, PYTHONUNBUFFERED: '1' }, stdio: ['ignore', 'pipe', 'pipe'], detached: true,
  });
  let log = '', link = '', posters = -1;
  proc.stdout.on('data', (b) => {
    log += b;
    link ||= /^Ali: (\S+)$/m.exec(log)?.[1] ?? '';
    const m = /^Posters: (\d+)$/m.exec(log);
    if (m) posters = Number(m[1]);
  });
  proc.stderr.on('data', (b) => { log += b; });
  const url = `http://127.0.0.1:${port}`;
  const stop = () => { try { process.kill(-proc.pid, 'SIGTERM'); } catch { /* gone */ } rmSync(dir, { recursive: true, force: true }); };
  for (let i = 0; ; i++) {
    if (proc.exitCode != null) { stop(); throw new Error(`qa.py exited:\n${log}`); }
    if (link && await fetch(`${url}/healthz`).then((r) => r.ok, () => false)) break;
    if (i > 600) { stop(); throw new Error(`qa.py did not start in 60 s:\n${log}`); }
    await new Promise((r) => setTimeout(r, 100));
  }
  return { url, link, posters, stop };
}

/** every picture on the page decoded, <img> and CSS backgrounds, each wait with its ceiling (as e2e/snap.spec.ts) */
const pictures = (page) => page.evaluate(() => {
  const urls = new Set();
  for (const el of document.querySelectorAll('*')) for (const ps of [null, '::before', '::after'])
    for (const m of getComputedStyle(el, ps).backgroundImage.matchAll(/url\("?([^")]+)"?\)/g)) urls.add(m[1]);
  const css = [...urls].map((u) => { const im = new Image(); im.src = u; return im; });
  const decoded = (i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]);
  return Promise.all([...document.images, ...css].map(decoded));
});

/** a phone in this theme with the app open as Ali (Telegram stood in for, as e2e/fixtures.ts does); route: before the load */
async function openApp(browser, qa, theme, path = '/', route) {
  const ctx = await browser.newContext({
    viewport: { width: WIDTH, height: HEIGHT }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, colorScheme: theme,
    userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148',
    reducedMotion: 'reduce', serviceWorkers: 'block',
  });
  // the launch's moments (a new award, the home-screen offer) seen already: they'd open over the screen
  await ctx.addInitScript(() => {
    try { localStorage.setItem('kb-install', '1'); localStorage.setItem('andr.asked', '1'); localStorage.setItem('andr.went', '1'); } catch { /* blocked */ }
    window.TelegramWebviewProxy = { postEvent() {} };
  });
  const page = await ctx.newPage();
  await page.clock.install(); // the real time, held by the script: the launch's greeting toast is run out below
  if (route) await route(page);
  const p = new URLSearchParams(qa.link.split('#')[1]);
  p.set('tgWebAppThemeParams', JSON.stringify(theme === 'dark' ? { bg_color: '#000000', text_color: '#ffffff' } : { bg_color: '#ffffff', text_color: '#000000' }));
  await page.goto(`${qa.url}${path}#${p}`);
  await page.locator(`html[data-theme="${theme}"]`).waitFor();
  return { ctx, page };
}

async function settle(page) {
  await page.getByRole('button', { name: 'Board games night', exact: true }).first().waitFor();
  await page.locator('.toast').waitFor({ timeout: 5000 }).catch(() => { /* no greeting this time */ });
  await page.clock.fastForward(10_000);
  await page.locator('.toast').waitFor({ state: 'detached' }).catch(() => {});
  await pictures(page);
  await page.waitForTimeout(300);
}

const qa = await startQa();
let browser;
try {
  if (qa.posters < 1) throw new Error('no picture in --covers decoded');
  const auth = { Authorization: `tma ${new URLSearchParams(qa.link.split('#')[1]).get('tgWebAppData')}` };
  const api = (path, body) => fetch(`${qa.url}/api${path}`, { method: body ? 'POST' : 'GET', headers: { ...auth, 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) })
    .then((r) => { if (!r.ok) throw new Error(`${path}: ${r.status}`); return r.json(); });
  for (const u of (await api('/me')).unlocked ?? []) await api('/me/unlocked', u); // Ali's awards celebrated
  const events = await api('/events');
  browser = process.env.PW_WS ? await chromium.connect(process.env.PW_WS, { exposeNetwork: '<loopback>' }) : await chromium.launch();
  mkdirSync(OUT, { recursive: true });
  for (let n = 1; n <= qa.posters; n++) {
    const ev = events.find((e) => e.title === `Poster ${n}`);
    if (!ev?.cover) throw new Error(`Poster ${n} has no cover in /api/events`);
    for (const theme of ['dark']) for (const look of ['a', 'b']) {
      // the Afisha: the hero is picked by the moment (lib/hero.ts), so every event wears this poster, as the server stored it
      const wear = (page) => page.route((u) => u.pathname === '/api/events', async (route) => {
        const r = await route.fetch();
        await route.fulfill({ response: r, json: (await r.json()).map((e) => ({ ...e, cover: ev.cover })) });
      });
      let { ctx, page } = await openApp(browser, qa, theme, `/?hero=${look}`, wear);
      await settle(page);
      await page.screenshot({ path: join(OUT, `poster-${n}-afisha-${look}-${theme}.png`) });
      await ctx.close();
      // its own sheet, by its link (the event as the server has it)
      ({ ctx, page } = await openApp(browser, qa, theme, `/?startapp=ev_${ev.id}`));
      const sheet = page.getByRole('dialog').filter({ hasText: 'Atrium' });
      await sheet.waitFor();
      await settle(page);
      await page.screenshot({ path: join(OUT, `poster-${n}-event-${look}-${theme}.png`) });
      await ctx.close();
    }
    console.log(`poster ${n}: 4 shots`);
  }
  console.log(`${qa.posters * 4} shots in ${OUT}`);
} finally {
  await browser?.close();
  qa.stop();
}
