import { afterEach, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => ({ call: vi.fn(async () => ({ url: 'https://x.kz/recap/a.jpg' })), count: vi.fn() }));
vi.mock('./api/client', () => ({ call: h.call }));
vi.mock('./stats', () => ({ count: h.count }));
afterEach(() => { vi.unstubAllGlobals(); vi.resetModules(); vi.clearAllMocks(); });

const pic = new Blob(['x'], { type: 'image/jpeg' });
async function telegram(platform: string, version: number) {
  const WebApp = { initData: 'x', platform, isVersionAtLeast: (v: string) => version >= Number(v), onEvent: vi.fn(), offEvent: vi.fn(), shareToStory: vi.fn(), downloadFile: vi.fn((_: unknown, cb: (ok: boolean) => void) => cb(true)), shareMessage: vi.fn() };
  vi.stubGlobal('window', { Telegram: { WebApp } });
  vi.stubGlobal('location', { search: '' });
  return { WebApp, ...(await import('./recapShare')) };
}
async function browser(navigator: object, shell: object = {}) {
  vi.stubGlobal('window', shell);
  vi.stubGlobal('location', { search: '' });
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
  vi.stubGlobal('navigator', { userAgent: 'iPhone', language: 'ru', ...navigator });
  return import('./recapShare');
}

it('offers what this Telegram can do', async () => {
  expect((await telegram('ios', 8)).ways(pic)).toEqual(['story', 'send', 'save']);
  vi.resetModules();
  expect((await telegram('android', 7.8)).ways(pic)).toEqual(['story', 'send']);
  vi.resetModules();
  expect((await telegram('tdesktop', 8)).ways(pic)).toEqual(['send', 'save']);
  vi.resetModules();
  expect((await telegram('ios', 7)).ways(pic)).toEqual(['send']);
});

it('a story and a download take one upload', async () => {
  const { WebApp, share } = await telegram('ios', 8);
  expect(await share('story', pic)).toBe(true);
  expect(WebApp.shareToStory).toHaveBeenCalledWith('https://x.kz/recap/a.jpg', { text: expect.stringMatching(/\?startapp=recap$/) });
  await share('save', pic);
  expect(WebApp.downloadFile).toHaveBeenCalledWith({ url: 'https://x.kz/recap/a.jpg', file_name: 'kbtu-recap.jpg' }, expect.any(Function));
  expect(h.call).toHaveBeenCalledTimes(1);
  WebApp.downloadFile.mockImplementationOnce((_, cb) => cb(false));
  expect(await share('save', pic)).toBe(false); // declined in Telegram's own question
  expect(h.count.mock.calls).toEqual([['do.recapshare'], ['do.recapshare']]);
});

it('a refused upload fails aloud and the next tap tries again', async () => {
  const { WebApp, share } = await telegram('ios', 8);
  h.call.mockRejectedValueOnce(new Error('offline'));
  await expect(share('story', pic)).rejects.toThrow();
  expect(WebApp.shareToStory).not.toHaveBeenCalled();
  expect(h.count).not.toHaveBeenCalled();
  expect(await share('story', pic)).toBe(true);
});

it("outside Telegram: the phone's sheet with the file, nothing uploaded, a closed sheet is no share", async () => {
  const sheet = vi.fn(async (_: ShareData) => {});
  const { share, ways } = await browser({ canShare: () => true, share: sheet });
  expect(ways(pic)).toEqual(['send', 'save']);
  expect(await share('send', pic)).toBe(true);
  expect(sheet.mock.calls[0][0].files![0].name).toBe('kbtu-recap.jpg');
  sheet.mockRejectedValueOnce(Object.assign(new Error(), { name: 'AbortError' }));
  expect(await share('send', pic)).toBe(false);
  expect(h.call).not.toHaveBeenCalled();
  expect(h.count).toHaveBeenCalledTimes(1);
});

it('a browser with no file sheet saves', async () => {
  expect((await browser({})).ways(pic)).toEqual(['save']);
});

it('the iPhone app has its share sheet alone, never a download', async () => {
  const shell = { kbNative: { v: 1, caps: [] }, webkit: { messageHandlers: { kb: {} } } };
  const { share, ways } = await browser({ canShare: () => true, share: vi.fn().mockRejectedValue(new Error('refused')) }, shell);
  expect(ways(pic)).toEqual(['send']);
  await expect(share('send', pic)).rejects.toThrow('refused');
});
