// The notifications switch of the home-screen app (Android, iOS 16.4+ Safari). Reading status never asks permission or creates a subscription.
import { api } from './api';
import { inApp } from './native';
import { inPlayApp, inTelegram } from './tg';


export const webPush = $state({ key: '', on: false, busy: false });
let revision = 0, ended = false;
let subscribing: Promise<PushSubscription> | undefined;

function canWebPush(): boolean {
  // The iPhone app (inApp) has APNs; iOS gives a page PushManager only once it runs from the home screen.
  return !inTelegram && !inApp && globalThis.isSecureContext && 'serviceWorker' in navigator
    && typeof PushManager !== 'undefined' && typeof Notification !== 'undefined'
    && (inPlayApp || (navigator as Navigator & { standalone?: boolean }).standalone === true || matchMedia('(display-mode: standalone)').matches);
}

function applicationKey(): Uint8Array<ArrayBuffer> {
  return Uint8Array.from(atob(webPush.key.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
}

function sameKey(sub: PushSubscription): boolean {
  const old = sub.options.applicationServerKey, key = applicationKey();
  return !!old && old.byteLength === key.length && new Uint8Array(old).every((b, i) => b === key[i]);
}

export async function loadWebPush(): Promise<void> {
  if (!canWebPush() || webPush.busy || ended) return;
  const at = ++revision;
  try {
    const [state, registration] = await Promise.all([
      api.webPush(), // off on the server: { key: '', on: false }
      navigator.serviceWorker.ready,
    ]);
    const sub = await registration.pushManager.getSubscription();
    if (at !== revision) return;
    webPush.key = state.key;
    // A disabled provider still leaves a way to unsubscribe this browser.
    webPush.on = state.on || !!sub && !state.key;
    // Permission may have been revoked in Android settings, or the provider may have rotated its key.
    if (webPush.on && (!sub || Notification.permission !== 'granted' || state.key && !sameKey(sub))) await setWebPush(false);
  } catch { /* keep the last status; retry when settings open */ }
}

async function unsubscribe(): Promise<void> {
  if (!('serviceWorker' in navigator)) return;
  const registration = await navigator.serviceWorker.getRegistration();
  const sub = await registration?.pushManager?.getSubscription();
  if (sub) await sub.unsubscribe();
}

/** Called after the server ends the session, before reloading, even with a permission prompt still open. */
export async function endWebPush(): Promise<void> {
  ended = true;
  revision++;
  webPush.on = false;
  // Sign-out reloads the page. Let a subscription already being created finish so it can be removed first.
  if (subscribing) await subscribing.then((sub) => sub.unsubscribe(), () => {});
  else await unsubscribe();
}

/** Only a tap on the consent switch may enable push. */
export async function setWebPush(on: boolean): Promise<boolean> {
  if (!canWebPush() || webPush.busy || ended || on && !webPush.key) return false;
  const at = ++revision, was = webPush.on;
  webPush.busy = true;
  webPush.on = on;
  let sub: PushSubscription | null = null;
  try {
    if (!on) {
      // Try both even when one fails: neither the server nor the browser should keep sending.
      const results = await Promise.allSettled([api.dropPushDevice(), unsubscribe()]);
      for (const r of results) if (r.status === 'rejected') throw r.reason;
      return true;
    }
    // Start the browser prompt in the tap's call stack, before any network or worker wait.
    const permission = await (Notification.permission === 'default' ? Notification.requestPermission() : Notification.permission);
    if (permission !== 'granted' || at !== revision) { webPush.on = false; return false; }
    const registration = await navigator.serviceWorker.ready;
    sub = await registration.pushManager.getSubscription();
    if (at !== revision) return false;
    if (sub && !sameKey(sub)) {
      await sub.unsubscribe();
      sub = null;
      if (at !== revision) return false;
    }
    if (!sub) {
      subscribing = registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: applicationKey() });
      sub = await subscribing;
    }
    if (at !== revision) return false;
    await api.subscribeWebPush(sub.toJSON());
    return at === revision;
  } catch (e) {
    if (on && !ended) await sub?.unsubscribe().catch(() => {});
    webPush.on = !ended && (on ? false : was);
    throw e;
  } finally {
    subscribing = undefined;
    webPush.busy = false;
  }
}

/** Can a one-tap offer turn push on here: the home-screen app with the server's key, push off, the browser not refused. */
export const pushOfferable = (): boolean => !!webPush.key && !webPush.on && typeof Notification !== 'undefined' && Notification.permission !== 'denied';

/** The question sheet with the push consent; yes is the Settings switch's tap. Resolves true once push is on. */
export async function offerWebPush(title: string, shown?: () => void): Promise<boolean> {
  if (!pushOfferable()) return false;
  // lazy: the sheet and the app's state come with the first offer, not with this module (Settings, the entrance)
  const got = await Promise.all([import('../ui/Ask.svelte'), import('./state/ui.svelte'), import('./state/session.svelte'), import('./i18n/index.svelte')]).catch(() => null);
  if (!got || !pushOfferable()) return false;
  const [{ default: Ask }, { open, say }, { loadMe }, { t }] = got;
  return new Promise((done) => {
    open(Ask, { title, text: t('set.pushConsent'), ok: t('set.pushOn'), cancel: t('set.pushLater'),
    // done runs inside the tap: iOS asks for permission only from a user gesture, so no await before setWebPush
    done: (yes: boolean) => {
      if (!yes) return done(false);
      setWebPush(true).then((on) => {
        if (on) void loadMe(true);
        else if (Notification.permission === 'denied') say(t('set.pushDenied'), 'warning_3d');
        done(on);
      }, () => { say(t('common.error'), 'warning_3d'); done(false); });
    } });
    shown?.();
  });
}
