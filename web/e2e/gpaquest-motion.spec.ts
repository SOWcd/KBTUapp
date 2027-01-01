// GPA Quest's opening as films, for a person to step through (the workflow gpaquest-motion: main's code beside the
// branch's, the same film; nothing is compared): screens/afisha/GpaQuest.svelte out of its badge on Today, the sign-in
// sheet, the game loading under the badge and the scene fading off it, Back into the badge. Every case the owner named:
// sign-in on and off, first time and consent given, a slow network, the game's page not loading, a fast double tap,
// Back in the middle, closed and opened again at once, back from another app, reduced motion; as Telegram's mini app,
// the Home Screen app and the browser (Chromium alone: WebKit drops the __Host- cookie on plain http).
//  - every 40 ms of the page's own time one picture (e2e/film.ts): e2e/results/motion/gpaquest/<set>/<clip>/NN.png, and
//    beside them probe.txt, per frame what a picture cannot tell: Telegram's header, background and bottom bar colours,
//    the page's theme-color (the Home Screen app's strip), how many panes, the scene and the frame.
// The game is a stub page (its header and bottom bar in its colours); never the real one. Only where GPAQUEST_MOTION is set.
import { mkdirSync, appendFileSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, type Phone, type Qa } from './fixtures';
import { held } from './film';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/motion/gpaquest';
const GAME = /^https:\/\/gpaquest\.web\.app\//;
const STUB = `<!doctype html><meta name="viewport" content="width=device-width"><title>stub</title>
<body style="margin:0;background:#101733;color:#fff;font:600 20px system-ui;display:grid;place-items:center;height:100vh">
<header style="position:fixed;inset:0 0 auto;height:104px;background:#0f2738"></header><nav style="position:fixed;inset:auto 0 0;height:63px;background:#fff"></nav>
<p id="stub">GPA Quest (stub)</p><script>parent.postMessage({ type: 'gpaquest-ready' }, '*');</script>`;
const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789'; // server/tools/qa.py DEMO

type Mode = 'tg' | 'web' | 'home';
type Net = 'stub' | 'slow' | 'fail';
type Stage = { page: Page; p?: Phone; mode: Mode };
type Clip = { name: string; frames: number; signin?: 'ask' | 'yes'; net?: Net; modes?: Mode[]; calm?: boolean; step?: number;
  /** what the finger does at this frame (0: the opening tap) */
  at: (st: Stage, frame: number) => Promise<void> };

// the card by its place (the first of Today's cards; a plain browser may speak English), the circle by the game's name
const tap = (page: Page, which: 'circle' | 'card' = 'circle') =>
  which === 'card' ? page.locator('.hc .hit').first() : page.getByRole('button', { name: ru['gq.name'], exact: true }).first();
/** a tap that lands even where a pane still covers the place (the second of a double tap, a reopen as the first goes), and never waits on the held clock (a click's "stable" check hung outside Telegram) */
const poke = (page: Page, which: 'circle' | 'card') => tap(page, which).evaluate((b) => b.dispatchEvent(new MouseEvent('click', { bubbles: true })));
/** The base film runs this spec against main's server, which may still know only the consent before this one. */
const agree = (post: (consent: string) => Promise<unknown>) => post('gq2').catch(() => post('gq1'));

async function back({ page, p, mode }: Stage) {
  if (p) return p.back.press();
  await page.evaluate(() => history.back()); // outside Telegram the phone's Back (and our pill) is history's
  void mode;
}
// by place, not words (a plain browser may speak English): the sheet's first button is Sign in, the second Play without; the clock is held, no wait for it to stand still
const button = (page: Page, key: 'gq.siOk' | 'gq.siGuest') => page.locator('.gq .acts button').nth(key === 'gq.siOk' ? 0 : 1).click({ force: true, timeout: 5000 });
const click = (page: Page, sel: string) => page.locator(sel).first().evaluate((b) => b.dispatchEvent(new MouseEvent('click', { bubbles: true })));
const dots = (page: Page) => click(page, 'header button.more');
/** a tile of our menu's shelf by its icon (a plain browser may speak English) */
const place = (page: Page, icon: 'map' | 'newspaper') => click(page, `header .tile:has(svg.lucide-${icon})`);
const away = (page: Page, hidden: boolean) => page.evaluate((h) => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => h }); document.dispatchEvent(new Event('visibilitychange')); }, hidden);

const CLIPS: Clip[] = [
  { name: 'off-open-back', frames: 48, modes: ['tg', 'web', 'home'], at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); if (i === 34) await back(st); } },
  { name: 'ask-sign-in', frames: 64, signin: 'ask', modes: ['tg', 'web', 'home'], at: async (st, i) => {
    if (i === 0) await poke(st.page, 'circle'); if (i === 16) await button(st.page, 'gq.siOk'); if (i === 50) await back(st); } },
  // the whole road from the big Today card (the owner's own, Jan 1): the card, the sign-in, the game, Back into the card;
  // and its opening again at a picture each 10 ms, for slow motion
  { name: 'card-road', frames: 100, signin: 'ask', modes: ['tg', 'home'], at: async (st, i) => { if (i === 0) await poke(st.page, 'card'); if (i === 34) await button(st.page, 'gq.siOk'); if (i === 76) await back(st); } },
  { name: 'card-open-slow', frames: 70, step: 10, signin: 'ask', at: async (st, i) => { if (i === 0) await poke(st.page, 'card'); } },
  { name: 'ask-guest', frames: 44, signin: 'ask', at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); if (i === 16) await button(st.page, 'gq.siGuest'); } },
  { name: 'consent-given', frames: 40, signin: 'yes', at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); if (i === 30) await back(st); } },
  { name: 'slow-network', frames: 60, net: 'slow', at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); } },
  { name: 'game-not-loading', frames: 40, net: 'fail', at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); } },
  { name: 'double-tap-card', frames: 40, at: async (st, i) => { if (i === 0) { await poke(st.page, 'card'); await poke(st.page, 'card'); } if (i === 28) await back(st); } },
  { name: 'back-mid-opening', frames: 30, at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); if (i === 4) await back(st); } },
  { name: 'back-mid-glide', frames: 40, signin: 'ask', at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); if (i === 16) await button(st.page, 'gq.siOk'); if (i === 19) await back(st); } },
  { name: 'close-reopen', frames: 56, at: async (st, i) => { if (i === 0) await poke(st.page, 'card'); if (i === 28) await back(st); if (i === 31) await poke(st.page, 'card'); } },
  { name: 'background-return', frames: 40, net: 'slow', at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); if (i === 8) await away(st.page, true); if (i === 20) await away(st.page, false); } },
  // over the game, a place from our four dots (the web app's pills): the map, the News; open, rest, Back, then the game
  { name: 'map-over', frames: 120, modes: ['home', 'web'], at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); if (i === 36) await dots(st.page); if (i === 42) await place(st.page, 'map'); if (i === 92) await back(st); } },
  { name: 'news-over', frames: 100, modes: ['home', 'web'], at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); if (i === 36) await dots(st.page); if (i === 42) await place(st.page, 'newspaper'); if (i === 72) await back(st); } },
  { name: 'calm-open-back', frames: 36, calm: true, signin: 'ask', at: async (st, i) => { if (i === 0) await poke(st.page, 'circle'); if (i === 10) await button(st.page, 'gq.siOk'); if (i === 26) await back(st); } },
];

async function route(page: Page, net: Net = 'stub') {
  await page.route(GAME, async (r) => {
    if (net === 'fail') return r.abort();
    if (net === 'slow') await new Promise((ok) => setTimeout(ok, 2500)); // real time: the page's clock is held
    return r.fulfill({ contentType: 'text/html', body: STUB }).catch(() => {});
  });
}

/** the app as this mode opens it, Today in view, the launch's own work done */
async function stage(mode: Mode, clip: Clip, open: (who: 'Ali', o?: { platform: 'ios'; beforeOpen?: (p: Page) => Promise<void> }) => Promise<Phone>, page: Page, qa: Qa): Promise<Stage> {
  const before = async (pg: Page) => {
    await route(pg, clip.net);
    await pg.addInitScript(() => { try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'off', told: true })); } catch { /* blocked */ } });
  };
  if (clip.calm) await page.emulateMedia({ reducedMotion: 'reduce' });
  if (mode === 'tg') {
    if (clip.signin === 'yes') { const p0 = await open('Ali', { platform: 'ios' }); await agree((consent) => p0.api('/api/gpaquest/consent', { consent })); }
    const p = await open('Ali', { platform: 'ios', beforeOpen: before });
    await page.waitForTimeout(2600);
    return { page, p, mode };
  }
  await before(page);
  await page.addInitScript(() => { // what lib/statusColor.ts lends iOS and writes, as it happens
    const log: string[] = ((window as unknown as { __strip: string[] }).__strip = []);
    new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) if (n instanceof HTMLElement) {
      if (n.dataset.statusSample) log.push(`box${n.dataset.statusSample}`);
      else if (n instanceof HTMLMetaElement && n.name === 'theme-color' && !n.media?.includes('light')) log.push(`meta${n.content}`);
    } }).observe(document, { childList: true, subtree: true });
  });
  await page.addInitScript((home) => {
    try { for (const k of ['kb-install', 'kb-open', 'kb-push-offered']) localStorage.setItem(k, '1'); } catch { /* no storage */ }
    // the iPhone's Home Screen app (lib/tg.ts iosHomeScreen): the film's Chromium carries a Pixel's user agent
    if (home) for (const [k, value] of [['standalone', true], ['userAgent', 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1']] as const)
      Object.defineProperty(navigator, k, { value });
  }, mode === 'home');
  expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
  // the demo account never gets the game and may not write (deps.py): its browser session is handed to Ali (1002, the tester)
  qa.sql(`UPDATE web_sessions SET user_id = (SELECT id FROM users WHERE tg_id = 1002); UPDATE users SET can_dm = 1 WHERE tg_id = 1002;`);
  if (clip.signin === 'yes') await agree(async (consent) => {
    const r = await page.request.post(`${qa.url}/api/gpaquest/consent`, { data: { consent }, headers: { 'x-kbtu': '1', origin: qa.url } });
    if (!r.ok()) throw new Error(`consent ${consent}: ${r.status()}`);
  });
  await page.goto(qa.url);
  await expect(tap(page)).toBeVisible();
  await page.waitForTimeout(2600);
  return { page, mode };
}

const probe = (page: Page) => page.evaluate(() => {
  const ev = (window as unknown as { __tg?: { events: [string, { color?: string } | null][] } }).__tg?.events ?? [];
  const last = (t: string) => ev.filter(([x]) => x === t).at(-1)?.[1]?.color ?? '-';
  const s = document.querySelector<HTMLElement>('.gq .scene'), f = document.querySelector('iframe[title="GPA Quest"]');
  return [`tg ${last('web_app_set_header_color')}/${last('web_app_set_background_color')}/${last('web_app_set_bottom_bar_color')}`,
    `meta ${[...document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')].map((m) => m.content).join(',')}`,
    `panes ${document.querySelectorAll('.pane:has(.gq)').length}`,
    `scene ${s ? `${s.className.replace(/svelte-\S+/g, '').replace(/\s+/g, ' ').trim()} ${(+getComputedStyle(s).opacity).toFixed(2)}` : '-'}`,
    `frame ${f ? (f.classList.contains('on') ? 'on' : 'off') : '-'}`, document.querySelector('.gq .failed') ? 'FAILED' : '',
    // the Home Screen app's strip as iOS 26 reads it (lib/statusColor.ts: a box lent for two frames), the capsule's and the pills' look
    `sample ${document.querySelector<HTMLElement>('[data-status-sample]')?.dataset.statusSample ?? '-'}`,
    `cap ${document.querySelector('.cap-theme')?.className.replace(/svelte-\S+/g, '').trim() || '-'} ${(() => { const c = document.querySelector('.cap'); return c ? getComputedStyle(c).backgroundColor : '-'; })()}`,
    `pills ${(() => { const b = document.querySelector('header.bar'); const m = document.querySelector('header button.more'); return b ? `${b.className.replace(/svelte-\S+/g, '').replace(/\s+/g, ' ').trim()} ${m ? getComputedStyle(m).backgroundColor : '-'}` : '-'; })()}`,
    `top ${document.querySelectorAll('.sheet, .pane').length}`,
    // each full-page layer as lib/statusColor.ts reads it: visibility, opacity, its top edge, its ground
    `layers ${[...document.querySelectorAll<HTMLElement>('.pane, .panel, .sheet')].map((el) => { const c = getComputedStyle(el), b = el.getBoundingClientRect();
      return `${el.classList[0]}:${c.visibility[0]}:${(+c.opacity).toFixed(2)}:${Math.round(b.top)},${Math.round(b.left)},${Math.round(b.right)}:${c.getPropertyValue('--status-ground').trim() || c.backgroundColor}`; }).join(' ')}`,
    // the strip's lent boxes and theme-color changes since the last picture
    `log ${((window as unknown as { __strip?: string[] }).__strip ?? []).splice(0).join(',')}`].join('  ');
});

async function film(st: Stage, clip: Clip, dir: string) {
  mkdirSync(`${dir}/${clip.name}`, { recursive: true });
  const step = await held(st.page);
  for (let i = 0; i < clip.frames; i++) {
    await clip.at(st, i);
    const n = String(i).padStart(2, '0');
    await st.page.screenshot({ path: `${dir}/${clip.name}/${n}.png`, scale: 'css' });
    appendFileSync(`${dir}/${clip.name}/probe.txt`, `${n}  ${await probe(st.page)}\n`);
    await step(clip.step ?? 40);
  }
}

const on = !!process.env.GPAQUEST_MOTION && !!process.env.PW_WS;
for (const signin of ['off', 'ask', 'yes'] as const) test.describe(() => {
  test.use({ qaArgs: [signin === 'off' ? '--gpaquest' : '--gpaquest-signin', '--demo'], reducedMotion: 'no-preference' });
  for (const clip of CLIPS.filter((c) => (c.signin ?? 'off') === signin)) for (const mode of clip.modes ?? ['tg']) {
    test(`film: ${clip.name} ${mode}`, async ({ open, page, qa }, info) => {
      const name = info.project.name;
      test.skip(!on || (mode !== 'tg' && !name.startsWith('chromium')), 'films only in their workflow; outside Telegram, Chromium');
      test.setTimeout(300_000);
      const st = await stage(mode, clip, open as never, page, qa);
      if (clip.net === 'fail') st.p?.allow(/gpaquest\.web\.app|net::ERR_FAILED/); // the game's page refused, on purpose
      await film(st, clip, `${OUT}/${name}-${mode}`);
    });
  }
});
