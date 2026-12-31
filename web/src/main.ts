import '@fontsource-variable/inter/opsz.css';
import './ui/tokens.css';
import './ui/base.css';
import { mount } from 'svelte';
import { hasWebSession, loadApp } from './lib/appChunk';
import { boot, hapticTaps, inTelegram, on, onAndroid, tg, tgDesktop } from './lib/tg';
import { bootOut } from './lib/boot';
import { reloadsOnChunkError } from './lib/reload';
import { native } from './lib/native';
import { i18n, loadLang } from './lib/i18n/index.svelte';
import { applyTheme, initialTheme } from './lib/state/theme.svelte';
import { ui } from './lib/state/ui.svelte';
import { sheets } from './lib/state/sheets';
import './lib/state/power.svelte'; // power saving's look before the first paint
import './lib/state/keyboard.svelte'; // the app's box at its height without a keyboard, before the first paint

document.documentElement.lang = i18n.lang;
// /ako#<secret>, /ako/o/<org>: admissions (server logic/ako.py), a page of its own in any browser, never the app's web shell
const admissions = /^\/ako(\/|$)/.test(location.pathname);
const web = !inTelegram && !admissions && !/^\/(show|screen)\/?$/.test(location.pathname);
// Start with the session check, never after its reply. Telegram always needs the app.
if (inTelegram || web && hasWebSession()) void loadApp().catch(() => {});
if (web) document.documentElement.dataset.web = '';
if (web && 'serviceWorker' in navigator) {
  // A cold notification tap can arrive before sign-in. App.svelte takes over this opener when it mounts.
  sheets.deepLink = (start) => { tg.startParam = start; };
  navigator.serviceWorker.addEventListener('message', ({ origin, data }) => {
    if (origin === location.origin && typeof data?.pushStart === 'string' && data.pushStart) sheets.deepLink(data.pushStart);
  });
}
// The side pills beside the capsule (ui/StandaloneBar): the web app's, and Telegram's on a computer, where Telegram's own
// buttons are in the window's header (owner, Nov 28: those corners stood empty). In its full screen too: there
// Telegram draws its buttons over the window's corners, and the pills keep clear of them (ui.full).
let hasDesktopBar = false;
const pills = () => { ui.pills = web || hasDesktopBar; ui.full = tgDesktop && tg.isFullscreen(); document.documentElement.toggleAttribute('data-pills', ui.pills); };
pills();
if (tgDesktop) on('fullscreenChanged', pills);
// the iPhone app draws the tab bar itself (UITabBar): Nav keeps only its corner button (lib/native.ts 'tabs')
if (native.has('tabs')) document.documentElement.dataset.ntabs = '';
// Telegram on Android reports its bottom inset (the system bar, 48 px) though the web view already ends above that bar
// or the bar is hidden in fullscreen: tokens.css drops it there (measured Nov 27: dock 58 px off the bottom)
if (inTelegram && onAndroid) document.documentElement.dataset.android = '';
// theme before the first paint: no white flash in dark mode
applyTheme(initialTheme(tg.colorScheme()));
boot(getComputedStyle(document.documentElement).getPropertyValue('--bg').trim() || '#000');

// A deploy replaces the lazily loaded screens, so an app opened before it fails to load its next sheet and the tap
// does nothing: reload into the new build (lib/reload: not offline, at most once in 15 s).
window.addEventListener('vite:preloadError', (e) => {
  let last = 0;
  try { last = Number(sessionStorage.getItem('kb-reloaded') ?? 0); } catch { /* no storage: reload anyway */ }
  if (!reloadsOnChunkError(navigator.onLine !== false, last, Date.now())) return;
  try { sessionStorage.setItem('kb-reloaded', String(Date.now())); } catch { /* as above */ }
  e.preventDefault();
  location.reload();
});

// WebKit (every iPhone, Telegram's webview too) applies :active only when a touch listener sits on the element or above
// it; without one, buttons outside the swipeable tabs and sheets didn't react to a press at all.
document.addEventListener('touchstart', () => {}, { passive: true });
hapticTaps();

// Desktop's bar and the language are independent; both must arrive before the same first render.
const standaloneBar = inTelegram && tgDesktop && !admissions && !/^\/(show|screen)\/?$/.test(location.pathname)
  && !(import.meta.env.DEV && new URLSearchParams(location.search).has('lab'))
  ? import('./ui/StandaloneBar.svelte').then((m) => m.default, () => undefined)
  : Promise.resolve(undefined);
// the app's language before the first render (index.html preloads its chunk with the entry); if it fails, Russian's
void loadLang(i18n.lang).catch(() => loadLang('ru')).catch(() => {}).then(async () => {
  const app = document.getElementById('app')!;
  // /show?lib=<key>: a library room's seats on its wall (screens/library/LibraryScreen.svelte), its own chunk, into the
  // body (#app is a phone-wide column on a computer)
  // /ako#<secret> or /ako/o/<org>: an applicant's page (no account, no Telegram, no tabs), its own chunk; in Telegram too
  // /smp: the creator's slides for the university (screens/smp/Deck.svelte), their own chunk, his alone: for anyone
  // else (the server answers 404) this address is the app, as any unknown one
  const deck = /^\/smp\/?$/.test(location.pathname) ? await import('./screens/smp/Deck.svelte').then(async (m) => ({ Deck: m.default, stats: await m.load() }), () => null) : null;
  if (deck?.stats) mount(deck.Deck, { target: document.body, props: { stats: deck.stats } }), bootOut();
  else if (admissions) bootOut(), mount((await import('./screens/ako/Ako.svelte')).default, { target: document.body });
  else if (/^\/(show|screen)\/?$/.test(location.pathname) && new URLSearchParams(location.search).has('lib')) mount((await import('./screens/library/LibraryScreen.svelte')).default, { target: document.body });
  // /kit: the new design system (ds/, DESIGN.md), every component in every state; its own chunk, linked from nowhere,
  // in production too so the e2e (e2e/kit.spec.ts) shoots the built app
  else if (/^\/kit\/?$/.test(location.pathname)) bootOut(), mount((await import('./ds/kit/Kit.svelte')).default, { target: app });
  // the design system's lab (every ui/ component in every state): the dev server only, its own chunk, `?lab` in the URL;
  // a production build drops this branch and the chunk with it
  else if (import.meta.env.DEV && new URLSearchParams(location.search).has('lab')) bootOut(), mount((await import('./screens/lab/Lab.svelte')).default, { target: app });
  // (index.html's boot screen is for outside Telegram: WebEntrance takes it over) The pills' chunk only on a computer:
  // a phone never loads it; without it (the network) the app opens as before
  else if (inTelegram) {
    const [{ default: App }, bar] = await Promise.all([loadApp(), standaloneBar]);
    hasDesktopBar = !!bar;
    pills();
    mount(App, { target: app, props: { standaloneBar: bar } }); // (App lets the boot screen go)
  }
  else mount((await import('./screens/WebEntrance.svelte')).default, { target: app });
  window.__kbStarted = true; // (the other languages load with Settings: profile/SettingsList.svelte)
});

// The worker keeps the whole offline app. Install after entry, not on the signed-out page: otherwise its background
// downloads undo the lighter entrance. Still 2 s after load at the earliest. Telegram on iOS has no service workers.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  const register = () => {
    const start = () => setTimeout(() => void navigator.serviceWorker.register('./sw.js', { updateViaCache: 'none' }).then((registration) => {
      if (!inTelegram) return;
      const keep = () => registration.active?.postMessage('kb:telegram-sdk');
      const incoming = registration.installing ?? registration.waiting;
      if (incoming) incoming.addEventListener('statechange', () => { if (incoming.state === 'activated') keep(); });
      keep();
    }).catch(() => {}), 2000);
    if (document.readyState === 'complete') start();
    else addEventListener('load', start, { once: true });
  };
  if (inTelegram) register();
  else addEventListener('kb:web-entered', register, { once: true });
}
