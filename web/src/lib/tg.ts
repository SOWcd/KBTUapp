// Telegram Mini App bridge. Every call is wrapped: outside Telegram, or in an older client,
// WebApp methods exist but THROW (WebAppMethodUnsupported), and one uncaught throw at start
// leaves a blank screen. Nothing in the app calls window.Telegram directly.

import { publicBaseUrl } from './links';
import { inApp, native, scan as nativeScan, scanClose } from './native';
import { replaceThemeColor, statusGround } from './statusColor';
import { PLAY_URL } from './play';
import { asLink } from './state/intent';

export { telegramAppLink } from './links';

type Inset = { top: number; bottom: number; left: number; right: number };
type InvoiceStatus = 'paid' | 'cancelled' | 'failed' | 'pending';
type TgUser = { id: number; first_name: string; last_name?: string; username?: string; language_code?: string; photo_url?: string };

interface WebApp {
  initData: string;
  initDataUnsafe: { user?: TgUser; start_param?: string };
  version: string;
  platform: string;
  colorScheme: 'light' | 'dark';
  isFullscreen?: boolean;
  viewportStableHeight?: number;
  safeAreaInset?: Inset;
  contentSafeAreaInset?: Inset;
  isVersionAtLeast(v: string): boolean;
  ready(): void;
  expand(): void;
  close(): void;
  requestFullscreen?(): void;
  exitFullscreen?(): void;
  disableVerticalSwipes?(): void;
  enableVerticalSwipes?(): void;
  isVerticalSwipesEnabled?: boolean;
  lockOrientation?(): void;
  setHeaderColor?(c: string): void;
  setBackgroundColor?(c: string): void;
  setBottomBarColor?(c: string): void;
  onEvent(e: string, cb: (...a: unknown[]) => void): void;
  offEvent(e: string, cb: (...a: unknown[]) => void): void;
  BackButton: { show(): void; hide(): void; onClick(cb: () => void): void; offClick(cb: () => void): void };
  HapticFeedback: {
    impactOccurred(s: 'light' | 'medium' | 'heavy' | 'rigid' | 'soft'): void;
    notificationOccurred(s: 'error' | 'success' | 'warning'): void;
    selectionChanged(): void;
  };
  showScanQrPopup?(p: { text?: string }, cb: (text: string) => boolean | void): void;
  closeScanQrPopup?(): void;
  openLink(url: string, o?: { try_browser?: string }): void;
  openTelegramLink(url: string): void;
  shareToStory?(mediaUrl: string, p?: { text?: string }): void;
  shareMessage?(id: string, cb?: (ok: boolean) => void): void;
  openInvoice?(url: string, cb?: (status: InvoiceStatus) => void): void;
  downloadFile?(p: { url: string; file_name: string }, cb?: (ok: boolean) => void): void;
  requestWriteAccess?(cb?: (ok: boolean) => void): void;
  readTextFromClipboard?(cb: (text: string | null) => void): void;
  addToHomeScreen?(): void;
  checkHomeScreenStatus?(cb: (s: string) => void): void;
  showAlert?(text: string): void;
  LocationManager?: { isInited: boolean; isLocationAvailable: boolean; isAccessRequested: boolean; isAccessGranted: boolean; init(cb: () => void): void;
    getLocation(cb: (d: { latitude: number; longitude: number; horizontal_accuracy?: number | null } | null) => void): void; openSettings(): void };
  DeviceOrientation?: { start(p: { refresh_rate?: number }): void; stop(): void; beta: number | null; gamma: number | null };
}

declare global {
  interface Window { Telegram?: { WebApp?: WebApp }; __kbStarted?: boolean }
}

const W: WebApp | undefined = typeof window !== 'undefined' ? window.Telegram?.WebApp : undefined;

/** Inside a real Telegram client (the script also loads in a plain browser, with platform 'unknown'). */
export const inTelegram = !!W?.initData;
/** A computer (Telegram Desktop, macOS, the web clients): the app is made for phones and works there in a phone-sized
 *  window. Telegram's phone platforms are ios, android and android_x. */
export const onComputer = inTelegram ? !/^(ios|android)/.test(W!.platform)
  : typeof matchMedia === 'function' && matchMedia('(hover: hover) and (pointer: fine)').matches; // a plain browser: a mouse, not a finger
/** Telegram on a computer, by its own platform name (Desktop, macOS, Unigram, the web clients): its Close, Back and menu
 *  are in the Mini App window's header, above the page, so the corners beside the capsule are empty and take the web
 *  app's side pills (ui.pills). An unnamed platform keeps the phone's bar. */
export const tgDesktop = inTelegram && /^(tdesktop|macos|unigram|web)/.test(W!.platform);
/** An Android phone (Telegram's android / android_x, or a plain browser saying so): its own steps come first. */
export const onAndroid = inTelegram ? /^android/.test(W!.platform) : typeof navigator !== 'undefined' && /Android/.test(navigator.userAgent);
/** Inside the installed Android app (the Google Play TWA, android/). Its launcher opens the page with the referrer
 *  android-app://<package>, the one mark only that app sets: display-mode standalone is also any home-screen shortcut
 *  Chrome made. Keep it across reloads of this tab. Ordinary Chrome tabs share local storage with the TWA, so the
 *  phone-wide mark counts only in a standalone window: the app's window a notification tap opened has no referrer. */
export const inPlayApp = !inTelegram && onAndroid && (() => {
  const launch = /^android-app:\/\/kz\.sow\.kbtu(?:\/|$)/.test(document.referrer);
  try {
    if (launch) sessionStorage.setItem('twa', '1'), localStorage.setItem('twa', '1');
    return !!sessionStorage.getItem('twa')
      || (!!localStorage.getItem('twa') && matchMedia('(display-mode: standalone)').matches);
  } catch { return launch; }
})();

/** An iPhone or iPad (Telegram's ios, or a plain browser saying so). */
export const onIos = inTelegram ? W!.platform === 'ios' : typeof navigator !== 'undefined' && /iPhone|iPad|iPod/.test(navigator.userAgent);
/** Safari installed from the Home Screen, whose status strip sits outside the document. */
export const iosHomeScreen = !inTelegram && !inApp && !onAndroid && typeof navigator !== 'undefined'
  && (navigator as Navigator & { standalone?: boolean }).standalone === true;

function can(v: string): boolean {
  try { return inTelegram && W!.isVersionAtLeast(v); } catch { return false; }
}

export function tgTry(fn: (w: WebApp) => void): void {
  if (!inTelegram || !W) return;
  try { fn(W); } catch { /* unsupported here; the app goes on without it */ }
}

export const tg = {
  initData: W?.initData ?? '',
  user: inTelegram ? W?.initDataUnsafe?.user ?? null : null,
  // a link Telegram opened as a plain URL (the guard bot's join request app: web_app_url) carries it in the query; so
  // does the iPhone app's launch from a notification (ios/: the push's "start"), and a kbtu.sow.kz link the Android app opens (any page can link
  // there: asLink, so none of them acts by itself)
  startParam: inTelegram || inApp ? W?.initDataUnsafe?.start_param || new URLSearchParams(location.search).get('startapp') || '' : inPlayApp ? asLink(new URLSearchParams(location.search).get('startapp') || '') : typeof location !== 'undefined' && new URLSearchParams(location.search).get('startapp') === 'mc' ? 'mc' : '',
  platform: W?.platform ?? 'unknown',
  /** the coarse device kind the server keeps (a Telegram computer client is desktop; its web clients and a plain browser, web) */
  kind: onAndroid ? 'android' : onIos ? 'ios' : inTelegram && !/^web/.test(W!.platform) ? 'desktop' : 'web',
  /** the installed Android app (inPlayApp): /api/me says so, and the account stops offering it */
  playApp: inPlayApp,
  // outside Telegram its script says 'light' whatever the phone uses: the system's own scheme there
  colorScheme: (): 'light' | 'dark' => (inTelegram ? W?.colorScheme : null) ?? (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'),
  can,
  /** a computer's Mini App window to full screen (Bot API 8.0+); false where the client can't */
  canFullscreen: (): boolean => onComputer && can('8.0') && !W?.isFullscreen,
  fullscreen: (): void => tgTry((w) => w.requestFullscreen?.()),
  exitFullscreen: (): void => tgTry((w) => w.exitFullscreen?.()),
  isFullscreen: (): boolean => !!W?.isFullscreen,
};

let felt = 0; // when the last haptic fired: the app-wide tap below stays quiet when a handler already gave one
const buzz = (fn: (h: NonNullable<WebApp['HapticFeedback']>) => void) => { felt = performance.now(); tgTry((w) => fn(w.HapticFeedback)); };
export const haptic = {
  tap: () => buzz((h) => h.impactOccurred('light')),
  soft: () => buzz((h) => h.impactOccurred('soft')),
  rigid: () => buzz((h) => h.impactOccurred('rigid')),
  select: () => buzz((h) => h.selectionChanged()),
  ok: () => buzz((h) => h.notificationOccurred('success')),
  warn: () => buzz((h) => h.notificationOccurred('warning')),
  error: () => buzz((h) => h.notificationOccurred('error')),
};

/** Every tap on something tappable is felt, one listener instead of a
 *  haptic in every handler; a handler's own haptic (ok, error, select...) wins, data-nohaptic opts a part out. */
export function hapticTaps(): void {
  if (!inTelegram) return;
  document.addEventListener('click', (e) => {
    const el = (e.target as Element | null)?.closest?.('button, a[href], [role="button"], [role="tab"], [role="switch"], [role="radio"], label, summary');
    if (!el || el.closest('[data-nohaptic]') || (el as HTMLButtonElement).disabled || el.getAttribute('aria-disabled') === 'true' || performance.now() - felt < 120) return;
    haptic.tap();
  });
}

let fullAt = 0; // when Telegram went full screen; 0: it already was, or never says (then the page's start)
/** ms until Telegram's left button on a phone has turned from the app's name into «Close»: 2.5 s after its full-screen
 *  buttons appear and 0.3 s of its own motion (Telegram-iOS FullscreenControlsComponent) */
export const closeIn = (): number => fullAt + 2800 - performance.now();

/** Start-up: full screen, no swipe-to-close while scrolling, colours that match the theme. */
export function boot(bg: string): void {
  if (!inTelegram) return;
  tgTry((w) => w.ready());
  tgTry((w) => w.expand());
  if (can('7.7')) tgTry((w) => w.disableVerticalSwipes?.());
  // full screen at once on a phone only: on a computer it is the person's choice (ui/StandaloneBar's button)
  on('fullscreenChanged', () => { if (W?.isFullscreen) fullAt ||= performance.now(); }); // before Capsule's own listener
  if (can('8.0') && !onComputer) tgTry((w) => w.requestFullscreen?.());
  // portrait only: the phone turned sideways keeps the app upright; Telegram on phones, 8.0+
  if (can('8.0') && !onComputer) tgTry((w) => w.lockOrientation?.());
  paint(bg);
}

/** Vertical swipes off while a page that needs every drag is open (GPA Quest's window); the undo puts them back as
 *  they were (boot already turns them off: then it changes nothing). */
export function holdSwipes(): () => void {
  if (!can('7.7') || !W) return () => {};
  const was = !!W.isVerticalSwipesEnabled;
  tgTry((w) => w.disableVerticalSwipes?.());
  return () => { if (was) tgTry((w) => w.enableVerticalSwipes?.()); };
}

/** Telegram's own surfaces (under the webview, the bottom bar) follow the app background, so nothing flashes white. */
export function paint(bg: string, foot = bg): void {
  if (!inTelegram) {
    if (iosHomeScreen) statusGround(bg);
    else replaceThemeColor(bg);
    return;
  }
  if (can('6.1')) { tgTry((w) => w.setBackgroundColor?.(bg)); tgTry((w) => w.setHeaderColor?.(bg)); }
  if (can('7.10')) tgTry((w) => w.setBottomBarColor?.(foot));
}

export function on(event: string, cb: () => void): () => void {
  if (!inTelegram && event === 'themeChanged') {
    const scheme = matchMedia('(prefers-color-scheme: light)');
    scheme.addEventListener('change', cb);
    return () => scheme.removeEventListener('change', cb);
  }
  tgTry((w) => w.onEvent(event, cb));
  return () => tgTry((w) => w.offEvent(event, cb));
}

/** The app's icon on the phone's home screen (Bot API 8.0): Telegram's own dialog, one tap (wanted an
 *  arrow to the ••• menu; the API does it without one). Status: 'unsupported' | 'unknown' | 'added' | 'missed'. */
export const homeScreen = {
  status: (): Promise<string> => new Promise((r) => {
    if (!can('8.0')) return r('unsupported');
    tgTry((w) => w.checkHomeScreenStatus?.(r));
    setTimeout(() => r('unknown'), 1500); // a client that never answers
  }),
  add: () => can('8.0') && tgTry((w) => w.addToHomeScreen?.()),
  /** Telegram's own alert: a hint too long for a toast */
  help: (text: string) => tgTry((w) => w.showAlert?.(text)),
  android: () => onAndroid, // Telegram X (android_x) too: its launchers swallow the dialog the same way
};

let webBack: ((slid?: boolean) => void) | undefined;
// Outside Telegram the phone's own Back (Android's button and edge swipe, the Play app's TWA, a browser) walks history:
// each page our Back can close has a history entry of its own, and popping one presses our Back. One entry for them all
// made an iPhone's swipe show the picture of the first page's opener, and the real page under popped in after it (iOS
// keeps a picture per entry, taken as the next one is added). Closed by our own Back pill, a page's entry is taken off
// again; a page that would not go is stepped forward to, never pushed without a tap (Chrome skips entries a page added
// with no user activation). Back on the root screen leaves the app as before.
const webHistory = !inTelegram && typeof history !== 'undefined';
const entry = (state: unknown): number => Number((state as { kbBack?: number } | null)?.kbBack) || 0;
let want = 0, have = webHistory ? entry(history.state) : 0; // pages open, entries on the stack (a reload keeps ours)
let own = false, closing = false; // our own step is on its way; a pressed Back is being answered
function step(by: number) { own = true; history.go(by); }
function sync(): void {
  if (!webHistory || own || closing) return;
  if (have > want) step(want - have);
  else while (have < want) history.pushState({ kbBack: ++have }, '');
}
/** An iPhone's browser or home-screen app slides the whole page on a swipe from the edge: no page drags itself too. */
export const phoneSwipes = webHistory && onIos && !inApp;
if (webHistory) addEventListener('popstate', (e) => {
  const was = have, ours = own;
  have = entry(e.state); own = false;
  if (ours || have >= was) return sync(); // our own step, or the phone's Forward: stepped back from
  const slid = phoneSwipes || e.hasUAVisualTransition;
  if (slid) landed();
  closing = true;
  webBack?.(slid);
  setTimeout(() => { // after the app's update
    closing = false;
    if (want > have && !own) step(Math.min(want, was) - have); else sync();
  });
});
/** The phone's swipe has already shown the page under: what our Back starts in its next moments ends at once, or the same
 *  page slid in twice (owner, Dec 11). Started before it, endless or scroll-driven animations play on. */
function landed(): void {
  const since = Number(document.timeline.currentTime), until = performance.now() + 150;
  const step = () => {
    for (const a of document.getAnimations()) if (startedIn(a, since)) a.finish();
    if (performance.now() < until) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
export const startedIn = (a: Pick<Animation, 'timeline' | 'playState' | 'startTime' | 'effect'>, since: number): boolean =>
  a.timeline === document.timeline && a.playState === 'running' && a.effect?.getComputedTiming().endTime !== Infinity
  && (a.startTime == null || Number(a.startTime) >= since);
export const backButton = {
  /** `pages`: how many our Back closes one by one */
  show(pages = 1) {
    want = pages;
    if (can('6.1')) tgTry((w) => w.BackButton.show()); else sync();
  },
  hide() {
    want = 0;
    if (can('6.1')) tgTry((w) => w.BackButton.hide()); else sync();
  },
  onClick(cb: (slid?: boolean) => void) {
    webBack = cb; // also inside Telegram: on a computer the bar's own Back pill (ui/StandaloneBar) presses it too
    const off = () => { if (webBack === cb) webBack = undefined; };
    if (!inTelegram) return off;
    tgTry((w) => w.BackButton.onClick(cb));
    return () => { off(); tgTry((w) => w.BackButton.offClick(cb)); };
  },
  click: () => webBack?.(),
};

export function openTelegramLink(url: string): void {
  if (inTelegram) tgTry((w) => w.openTelegramLink(url));
  else location.assign(url);
}

/** `web`: always the browser, never a Telegram deep link (an online event's meeting). `safari`: asks Telegram for the phone's
 *  Safari, not its own browser (7.6; an older one opens its own) */
export function openLink(url: string, web = false, safari = false): void {
  if (!web && url.startsWith('https://t.me/')) openTelegramLink(url);
  else if (inTelegram) tgTry((w) => (safari ? w.openLink(url, { try_browser: 'safari' }) : w.openLink(url)));
  else {
    // a link pressed, not window.open: iOS offers only a link to the app that owns it (a bank's), a window it just opens,
    // and a bank's page with no app under it is a blank sheet
    const a = document.createElement('a');
    a.href = url; a.target = '_blank'; a.rel = 'noopener';
    a.click();
  }
}

export function openInstallGuide(): void {
  openLink(publicBaseUrl + '/install', true);
}

/** The app's Google Play page (lib/play.ts), outside Telegram: Android hands it to the Play Store app. The referrer
 *  tells Play Console's acquisition report where the install came from (`from`: the sheet, Profile's row, the Afisha's banner). */
export function openPlayStore(from: 'invite' | 'row' | 'banner'): void {
  openLink(`${PLAY_URL}&referrer=${encodeURIComponent(`utm_source=telegram&utm_medium=${from}`)}`, true);
}

/** QR scanner (phones only): the iPhone app's own, else Telegram's popup. `onText` returns true to close it.
 *  Returns false when unavailable. */
export function scanQr(text: string, onText: (value: string) => boolean): boolean {
  if (native.has('scan')) { nativeScan(text, onText); return true; }
  if (!can('6.4') || !W?.showScanQrPopup) return false;
  tgTry((w) => w.showScanQrPopup!({ text }, (v) => onText(v)));
  return true;
}

export function closeScanner(): void { scanClose(); if (can('6.4')) tgTry((w) => w.closeScanQrPopup?.()); }

/** Telegram's own payment window can take Stars here: they came with Bot API 7.4, an older client hides the option. */
export const canStars = (): boolean => can('7.4') && !!W?.openInvoice;

export function openInvoice(url: string, cb: (status: InvoiceStatus) => void): void {
  try { W!.openInvoice!(url, cb); } catch { cb('failed'); } // another invoice is open, or the link is refused
}

/** true: sent; false: the picker closed; null: this client can't share a card (Telegram Desktop said UNSUPPORTED). */
function shareMessage(preparedId: string): Promise<boolean | null> {
  return new Promise((done) => {
    if (!can('8.0') || !W?.shareMessage) return done(null);
    const off = on('shareMessageFailed', () => { off(); done(null); });
    // a second tap while the picker opens throws (WebAppShareMessageOpened): the share ends there, never hangs
    try { W!.shareMessage!(preparedId, (ok) => { off(); done(!!ok); }); } catch { off(); done(false); }
  });
}

/** Telegram's own story editor on this phone (Bot API 7.8), and it opened with a picture at a public https address:
 *  whether the story went out, Telegram never says; it throws where the editor can't open. */
export const canStory = (): boolean => !onComputer && can('7.8') && !!W?.shareToStory;
export function openStory(url: string, text: string): void { W!.shareToStory!(url, { text }); }

/** Everything shared into chats is our bot's card, made by the server from its own templates (never the client's words).
 *  In Telegram: the card itself, text and a button (savePreparedInlineMessage, initData-checked), in Telegram's chat
 *  picker. Outside Telegram (a browser, the Android and iPhone apps): the server holds the same card for our bot, and
 *  Telegram opens on the bot's chat with it and a "Send to a chat" button. Where there are no cards at all (Telegram
 *  older than Bot API 8.0 or on a computer, an account with no Telegram): the same card's words with its button's link
 *  under them, in the phone's share sheet or Telegram's share link. A failure throws (the caller says so), never a bare link. */
/** ready: the card is made and the picker opens now (the caller's "making the link" ends there, not when a chat is picked) */
/** the capsule's "Making the link…" for every share (ui.svelte.ts sets it: tg.ts can't import the state) */
let shareBusy: (on: boolean) => void = () => {};
export function onShareBusy(f: (on: boolean) => void): void { shareBusy = f; }

export async function shareCard(card: Record<string, string | number | boolean | null>, ready?: () => void): Promise<boolean> {
  shareBusy(true);
  try { return await shareVia(card, () => { shareBusy(false); ready?.(); }); }
  finally { shareBusy(false); }
}

/** Telegram's share picker with our words first, the link under them (its `text` param would go below the link). */
export function tgShare(link: string, text: string) {
  openLink(`https://t.me/share/url?url=${encodeURIComponent(`${text}\n${link}`)}`);
}

/** The server's answer for a card: in Telegram signed by initData (the dev server still reads it from the body), in a
 *  browser or the phone apps by the session cookie and the app's header (client.ts authHeaders; without it the CSRF
 *  check refused the call and the bare bot link went out: the owner's award, Nov 25) */
async function cardOf(card: Record<string, string | number | boolean | null>): Promise<Record<string, unknown>> {
  const r = await fetch('/api/share', { method: 'POST', headers: { ...(inTelegram ? { Authorization: `tma ${W!.initData}` } : { 'X-KBTU': '1' }), 'Content-Type': 'application/json' },
    body: JSON.stringify(inTelegram ? { ...card, initData: W!.initData } : card) });
  // the store reviewer's made-up things have no page to share: the app itself, through the phone's own sheet
  if (r.status === 403 && (await r.clone().json().catch(() => null))?.message === 'demo') return { link: location.origin, text: 'KBTU App' };
  if (!r.ok) throw new Error('share');
  return r.json();
}

async function shareVia(card: Record<string, string | number | boolean | null>, ready: () => void): Promise<boolean> {
  if (inTelegram && can('8.0') && W?.shareMessage) {
    const { id } = await cardOf(card);
    if (typeof id !== 'string') throw new Error('share');
    ready();
    const sent = await shareMessage(id); // true once the user picked a chat
    if (sent !== null) return sent;
    // a client without cards (Telegram Desktop says so only now): the words below, from a fresh card (a one-time link's
    // first copy was never sent and runs out unused)
  }
  let made: Record<string, unknown> = {};
  if (!inTelegram) {
    // a browser, the phone apps: the server holds the same card for our bot and gives its start link; Telegram opens on
    // the bot's chat with the card and a "Send to a chat" button (bot_dm.py _share_start). An account with no Telegram:
    // the card's words and its button's link (an award or club link is minted there), as below
    made = await cardOf({ ...card, handoff: true });
    if (typeof made.open === 'string') {
      ready();
      openLink(made.open);
      return false; // the card goes out in Telegram: we never learn whether it was sent
    }
  }
  const { link, text } = typeof made.link === 'string' ? made : await cardOf({ ...card, link: true });
  if (typeof link !== 'string' || typeof text !== 'string') throw new Error('share');
  ready();
  // a phone outside Telegram (a browser, the Android app's Chrome, the iPhone app's web view): its own share sheet, any
  // messenger; it refuses when the tap's moment has passed (Safari's is short): Telegram's share link then
  if (!inTelegram && !onComputer && navigator.share) {
    try { await navigator.share({ text: `${text}\n${link}` }); return true; }
    catch (e) { if ((e as Error)?.name === 'AbortError') return false; } // closed the sheet
  }
  tgShare(link, text);
  return false; // the link opens Telegram's own picker: we never learn whether it was sent
}

/** Files (CSV) — `<a download>` does nothing in Telegram webviews; Bot API 8.0 has a real download.
 *  false: Telegram asked and the person said no; a browser never tells. */
export async function downloadFile(url: string, fileName: string): Promise<boolean> {
  if (can('8.0') && W?.downloadFile) return new Promise((done) => { try { W!.downloadFile!({ url, file_name: fileName }, done); } catch { done(false); } });
  if (inTelegram) { openLink(url, true, can('7.6')); return true; }
  const a = document.createElement('a');
  a.href = url; a.download = fileName; a.click();
  return true;
}

export const canAskWrite = (): boolean => can('6.9') && !!W?.requestWriteAccess;
export function requestWriteAccess(): Promise<boolean> {
  return new Promise((done) => {
    if (!canAskWrite()) return done(false);
    try { W!.requestWriteAccess!((ok) => done(!!ok)); } catch { done(false); } // it throws while another ask is open
  });
}

/** The clipboard's text: Telegram's own reader where it answers (6.4+; only some launches may read it), else the
 *  browser's; null when neither may (the field stays to paste by hand). Telegram can stay silent: a second's wait */
export async function readClipboard(): Promise<string | null> {
  if (can('6.4') && W?.readTextFromClipboard) {
    const got = await new Promise<string | null>((done) => {
      const t = setTimeout(() => done(null), 1000);
      tgTry((w) => w.readTextFromClipboard!((x) => { clearTimeout(t); done(x || null); }));
    });
    if (got) return got;
  }
  try { return (await navigator.clipboard?.readText()) || null; } catch { return null; }
}

export function deviceOrientation() { return can('8.0') ? W?.DeviceOrientation ?? null : null; }
