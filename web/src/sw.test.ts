import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const scope = 'https://kbtu.example/';
let handlers: Record<string, (event: any) => void>;
const showNotification = vi.fn(), matchAll = vi.fn(), openWindow = vi.fn();
beforeEach(async () => {
  vi.resetModules();
  vi.resetAllMocks();
  handlers = {};
  vi.stubGlobal('self', {
    registration: { scope, showNotification },
    clients: { matchAll, openWindow },
    addEventListener: (type: string, handler: (event: any) => void) => { handlers[type] = handler; },
  });
  showNotification.mockResolvedValue(undefined);
  matchAll.mockResolvedValue([]);
  openWindow.mockResolvedValue(null);
  await import('./sw');
});
afterEach(() => vi.unstubAllGlobals());

async function fire(type: string, event: Record<string, unknown>) {
  const waitUntil = vi.fn();
  handlers[type]({ ...event, waitUntil });
  await Promise.all(waitUntil.mock.calls.map(([p]) => p));
  return waitUntil;
}
const notification = (start?: unknown) => ({ data: { start }, close: vi.fn() });

it('displays the server payload and opens its screen on a tap from a cold start', async () => {
  const postMessage = vi.fn();
  openWindow.mockResolvedValue({ postMessage });
  const shown = await fire('push', { data: { json: () => ({ body: 'Your event starts soon', start: 'ev_42' }) } });
  expect(shown).toHaveBeenCalledOnce();
  expect(showNotification).toHaveBeenCalledWith('KBTU App', {
    body: 'Your event starts soon', icon: scope + 'icon-192.png', data: { start: 'ev_42' },
  });
  const note = { ...showNotification.mock.calls[0][1], close: vi.fn() };
  const clicked = await fire('notificationclick', { notification: note });
  expect(clicked).toHaveBeenCalledOnce();
  expect(note.close).toHaveBeenCalledOnce();
  expect(openWindow).toHaveBeenCalledWith(scope);
  expect(postMessage).toHaveBeenCalledWith({ pushStart: 'ev_42' });
});

it("shows the template's own title over its words", async () => {
  await fire('push', { data: { json: () => ({ title: 'New friend', body: 'A B: now you see who goes where', start: 'friends' }) } });
  expect(showNotification).toHaveBeenCalledWith('New friend', expect.objectContaining({ body: 'A B: now you see who goes where' }));
});

it('focuses the open app and sends its deep link without a reload', async () => {
  const postMessage = vi.fn(), focus = vi.fn().mockResolvedValue({ postMessage });
  matchAll.mockResolvedValue([{ url: scope + '?lang=en', frameType: 'top-level', focus }]);
  await fire('notificationclick', { notification: notification('cl_8') });
  expect(matchAll).toHaveBeenCalledWith({ type: 'window' });
  expect(focus).toHaveBeenCalledOnce();
  expect(openWindow).not.toHaveBeenCalled();
  expect(postMessage).toHaveBeenCalledWith({ pushStart: 'cl_8' });
});

it('skips other pages and frames and opens the app if its previous window closed', async () => {
  const other = vi.fn(), closed = vi.fn().mockRejectedValue(new Error('closed'));
  matchAll.mockResolvedValue([
    { url: scope + 'show', frameType: 'top-level', focus: other },
    { url: scope, frameType: 'nested', focus: other },
    { url: scope, frameType: 'top-level', focus: closed },
  ]);
  await fire('notificationclick', { notification: notification('ev_42') });
  expect(other).not.toHaveBeenCalled();
  expect(closed).toHaveBeenCalledOnce();
  expect(openWindow).toHaveBeenCalledWith(scope);
});

it('opens the app home for a notification without a screen', async () => {
  const postMessage = vi.fn();
  openWindow.mockResolvedValue({ postMessage });
  await fire('notificationclick', { notification: notification() });
  expect(openWindow).toHaveBeenCalledWith(scope);
  expect(postMessage).not.toHaveBeenCalled();
});

it.each([null, { json: () => ({ body: 5 }) }, { json: () => { throw new SyntaxError(); } }])('ignores malformed pushes', async (data) => {
  await fire('push', { data });
  expect(showNotification).not.toHaveBeenCalled();
});
