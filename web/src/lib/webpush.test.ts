import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { api } from './api';

vi.mock('./api', async () => ({ ...(await import('./api/errors')), api: { webPush: vi.fn(), subscribeWebPush: vi.fn(), dropPushDevice: vi.fn() } }));
const platform = vi.hoisted(() => ({ inPlayApp: true, inTelegram: false, onAndroid: true }));
vi.mock('./tg', () => platform);
const shell = vi.hoisted(() => ({ inApp: false }));
vi.mock('./native', () => shell);

const key = 'BPr_', bytes = new Uint8Array([4, 250, 255]);
const json = { endpoint: 'https://fcm.googleapis.com/fake', keys: { p256dh: 'public', auth: 'secret' } };
const sub = { toJSON: () => json, options: { applicationServerKey: bytes.buffer }, unsubscribe: vi.fn() };
const manager = { getSubscription: vi.fn(), subscribe: vi.fn() };
const registration = { pushManager: manager };
const worker = { getRegistration: vi.fn(), ready: Promise.resolve(registration) };
const notification = { permission: 'default', requestPermission: vi.fn() };
let push: typeof import('./webpush.svelte');

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

beforeEach(async () => {
  vi.resetModules();
  vi.resetAllMocks();
  Object.assign(platform, { inPlayApp: true, inTelegram: false, onAndroid: true });
  shell.inApp = false;
  vi.stubGlobal('navigator', { serviceWorker: worker });
  vi.stubGlobal('isSecureContext', true);
  vi.stubGlobal('PushManager', function () {});
  vi.stubGlobal('Notification', notification);
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
  notification.permission = 'default';
  notification.requestPermission.mockResolvedValue('granted');
  worker.getRegistration.mockResolvedValue(registration);
  worker.ready = Promise.resolve(registration);
  manager.getSubscription.mockResolvedValue(null);
  manager.subscribe.mockResolvedValue(sub);
  sub.unsubscribe.mockResolvedValue(true);
  vi.mocked(api.webPush).mockResolvedValue({ key, on: false });
  vi.mocked(api.subscribeWebPush).mockResolvedValue(undefined);
  vi.mocked(api.dropPushDevice).mockResolvedValue(undefined);
  push = await import('./webpush.svelte');
});
afterEach(() => vi.unstubAllGlobals());

it('reads status on load without requesting permission, subscribing, or posting', async () => {
  await push.loadWebPush();
  expect(push.webPush).toMatchObject({ key, on: false });
  expect(notification.requestPermission).not.toHaveBeenCalled();
  expect(manager.subscribe).not.toHaveBeenCalled();
  expect(api.subscribeWebPush).not.toHaveBeenCalled();
});

it('starts permission synchronously on opt-in, uses the VAPID key, and posts the subscription', async () => {
  await push.loadWebPush();
  const saving = push.setWebPush(true);
  expect(push.webPush).toMatchObject({ on: true, busy: true });
  expect(notification.requestPermission).toHaveBeenCalledOnce();
  await expect(saving).resolves.toBe(true);
  expect(manager.subscribe).toHaveBeenCalledWith({ userVisibleOnly: true, applicationServerKey: bytes });
  expect(api.subscribeWebPush).toHaveBeenCalledWith(json);
  expect(push.webPush).toMatchObject({ on: true, busy: false });
});

it.each(['denied', 'default'])('does not subscribe when permission is %s', async (permission) => {
  await push.loadWebPush();
  notification.requestPermission.mockResolvedValue(permission);
  await expect(push.setWebPush(true)).resolves.toBe(false);
  expect(manager.subscribe).not.toHaveBeenCalled();
  expect(api.subscribeWebPush).not.toHaveBeenCalled();
  expect(push.webPush.on).toBe(false);
});

it('does not repeat a denied permission prompt', async () => {
  await push.loadWebPush();
  notification.permission = 'denied';
  await expect(push.setWebPush(true)).resolves.toBe(false);
  expect(notification.requestPermission).not.toHaveBeenCalled();
});

it('reuses a matching subscription only after an explicit opt-in', async () => {
  manager.getSubscription.mockResolvedValue(sub);
  notification.permission = 'granted';
  await push.loadWebPush();
  expect(push.webPush.on).toBe(false);
  expect(api.subscribeWebPush).not.toHaveBeenCalled();
  await push.setWebPush(true);
  expect(manager.subscribe).not.toHaveBeenCalled();
  expect(notification.requestPermission).not.toHaveBeenCalled();
  expect(api.subscribeWebPush).toHaveBeenCalledWith(json);
});

it('replaces a subscription made with an old VAPID key', async () => {
  const old = { ...sub, options: { applicationServerKey: new Uint8Array([4, 1, 2]).buffer }, unsubscribe: vi.fn().mockResolvedValue(true) };
  manager.getSubscription.mockResolvedValue(old);
  notification.permission = 'granted';
  await push.loadWebPush();
  expect(push.webPush.on).toBe(false);
  expect(api.subscribeWebPush).not.toHaveBeenCalled();
  await push.setWebPush(true);
  expect(old.unsubscribe).toHaveBeenCalledOnce();
  expect(manager.subscribe).toHaveBeenCalledOnce();
  expect(api.subscribeWebPush).toHaveBeenCalledWith(json);
});

it('waits for the delayed worker before offering opt-in', async () => {
  const ready = deferred<typeof registration>();
  worker.ready = ready.promise;
  const loading = push.loadWebPush();
  expect(push.webPush.key).toBe('');
  expect(notification.requestPermission).not.toHaveBeenCalled();
  ready.resolve(registration);
  await loading;
  expect(push.webPush.key).toBe(key);
});

it('recognizes an existing opt-in without posting the keys again', async () => {
  manager.getSubscription.mockResolvedValue(sub);
  notification.permission = 'granted';
  vi.mocked(api.webPush).mockResolvedValue({ key, on: true });
  await push.loadWebPush();
  expect(push.webPush.on).toBe(true);
  expect(api.subscribeWebPush).not.toHaveBeenCalled();
  expect(notification.requestPermission).not.toHaveBeenCalled();
  expect(manager.subscribe).not.toHaveBeenCalled();
});

it('removes a registered device if Android permission was revoked', async () => {
  notification.permission = 'denied';
  vi.mocked(api.webPush).mockResolvedValue({ key, on: true });
  await push.loadWebPush();
  expect(api.dropPushDevice).toHaveBeenCalledOnce();
  expect(push.webPush.on).toBe(false);
  expect(notification.requestPermission).not.toHaveBeenCalled();
});

it('rolls back the browser subscription if the server rejects it', async () => {
  await push.loadWebPush();
  vi.mocked(api.subscribeWebPush).mockRejectedValue(new Error('offline'));
  await expect(push.setWebPush(true)).rejects.toThrow('offline');
  expect(sub.unsubscribe).toHaveBeenCalledOnce();
  expect(push.webPush).toMatchObject({ on: false, busy: false });
});

it('unsubscribes from both server and browser on opt-out', async () => {
  manager.getSubscription.mockResolvedValue(sub);
  notification.permission = 'granted';
  vi.mocked(api.webPush).mockResolvedValue({ key, on: true });
  await push.loadWebPush();
  expect(push.webPush.on).toBe(true);
  await expect(push.setWebPush(false)).resolves.toBe(true);
  expect(api.dropPushDevice).toHaveBeenCalledOnce();
  expect(sub.unsubscribe).toHaveBeenCalledOnce();
  expect(push.webPush.on).toBe(false);
  expect(notification.requestPermission).not.toHaveBeenCalled();
});

it('still unsubscribes locally if server cleanup fails, keeping the switch retryable', async () => {
  manager.getSubscription.mockResolvedValue(sub);
  push.webPush.on = true;
  vi.mocked(api.dropPushDevice).mockRejectedValue(new Error('offline'));
  await expect(push.setWebPush(false)).rejects.toThrow('offline');
  expect(sub.unsubscribe).toHaveBeenCalledOnce();
  expect(push.webPush).toMatchObject({ on: true, busy: false });
});

it('allows opt-out after the operator disables VAPID', async () => {
  notification.permission = 'granted';
  manager.getSubscription.mockResolvedValue(sub);
  vi.mocked(api.webPush).mockResolvedValue({ key: '', on: false });
  await push.loadWebPush();
  expect(push.webPush).toMatchObject({ key: '', on: true });
  await push.setWebPush(false);
  expect(api.dropPushDevice).toHaveBeenCalledOnce();
  expect(sub.unsubscribe).toHaveBeenCalledOnce();
});

it('ignores double taps and a stale status read during opt-in', async () => {
  const status = deferred<{ key: string; on: boolean }>(), permission = deferred<string>();
  await push.loadWebPush();
  vi.mocked(api.webPush).mockReturnValue(status.promise);
  const loading = push.loadWebPush();
  notification.requestPermission.mockReturnValue(permission.promise);
  const saving = push.setWebPush(true);
  await expect(push.setWebPush(true)).resolves.toBe(false);
  status.resolve({ key, on: false });
  await loading;
  expect(push.webPush.on).toBe(true);
  permission.resolve('granted');
  await saving;
  expect(manager.subscribe).toHaveBeenCalledOnce();
});

it('sign-out unsubscribes locally and cancels a pending permission prompt', async () => {
  const permission = deferred<string>();
  await push.loadWebPush();
  notification.requestPermission.mockReturnValue(permission.promise);
  const saving = push.setWebPush(true);
  manager.getSubscription.mockResolvedValue(sub);
  await push.endWebPush();
  permission.resolve('granted');
  await expect(saving).resolves.toBe(false);
  expect(sub.unsubscribe).toHaveBeenCalledOnce();
  expect(api.subscribeWebPush).not.toHaveBeenCalled();
  expect(push.webPush.on).toBe(false);
});

it('waits for a pending subscription to be removed before sign-out reloads the app', async () => {
  const subscription = deferred<typeof sub>();
  await push.loadWebPush();
  manager.subscribe.mockReturnValue(subscription.promise);
  const saving = push.setWebPush(true);
  await vi.waitFor(() => expect(manager.subscribe).toHaveBeenCalledOnce());
  const leaving = push.endWebPush();
  subscription.resolve(sub);
  await leaving;
  await expect(saving).resolves.toBe(false);
  expect(sub.unsubscribe).toHaveBeenCalledOnce();
  expect(api.subscribeWebPush).not.toHaveBeenCalled();
});

it.each(['iphone app', 'telegram', 'standalone telegram', 'browser', 'insecure', 'unsupported', 'standalone without PushManager'])('does nothing on %s', async (kind) => {
  if (kind === 'iphone app') shell.inApp = true; // APNs there
  if (kind.includes('telegram')) platform.inTelegram = true;
  if (kind.startsWith('standalone')) { platform.inPlayApp = false; vi.stubGlobal('matchMedia', () => ({ matches: true })); }
  if (kind === 'browser') platform.inPlayApp = false;
  if (kind === 'insecure') vi.stubGlobal('isSecureContext', false);
  if (kind.includes('unsupported') || kind.includes('PushManager')) vi.stubGlobal('PushManager', undefined);
  await push.loadWebPush();
  await expect(push.setWebPush(true)).resolves.toBe(false);
  expect(api.webPush).not.toHaveBeenCalled();
  expect(notification.requestPermission).not.toHaveBeenCalled();
});

it('supports an Android home-screen install without the Play referrer', async () => {
  platform.inPlayApp = false;
  vi.stubGlobal('matchMedia', () => ({ matches: true }));
  await push.loadWebPush();
  await expect(push.setWebPush(true)).resolves.toBe(true);
});

it.each(['navigator.standalone', 'display-mode'])('supports an iPhone home-screen app (%s)', async (how) => {
  Object.assign(platform, { inPlayApp: false, onAndroid: false });
  if (how === 'display-mode') vi.stubGlobal('matchMedia', () => ({ matches: true }));
  else vi.stubGlobal('navigator', { serviceWorker: worker, standalone: true });
  await push.loadWebPush();
  expect(push.webPush.key).toBe(key);
  await expect(push.setWebPush(true)).resolves.toBe(true);
  expect(api.subscribeWebPush).toHaveBeenCalledWith(json);
});
