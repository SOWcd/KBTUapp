import { afterEach, expect, it, vi } from 'vitest';

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); vi.useRealTimers(); vi.resetModules(); });

const file = () => new File(['image'], 'kbtu-photo.jpg', { type: 'image/jpeg' });
const path = `/media/ab/${'ab'.repeat(32)}.jpg?download=1`;

async function browser(nav: object = {}, native = false) {
  vi.stubGlobal('window', native ? { kbNative: { v: 1, caps: [] }, webkit: { messageHandlers: { kb: {} } } } : {});
  vi.stubGlobal('location', { search: '' });
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
  vi.stubGlobal('navigator', { userAgent: 'iPhone', language: 'en', ...nav });
  return import('./photoSave');
}

async function telegram(platform: string, version = 8) {
  const downloadFile = vi.fn((_: unknown, cb: (ok: boolean) => void) => cb(true));
  vi.stubGlobal('window', { Telegram: { WebApp: { initData: 'x', platform, isVersionAtLeast: (v: string) => version >= Number(v), downloadFile } } });
  vi.stubGlobal('location', { search: '' });
  return { downloadFile, ...(await import('./photoSave')) };
}

it.each(['ios', 'android', 'web', 'weba', 'tdesktop'])('Telegram %s downloads the public HTTPS address without a file fetch', async (platform) => {
  const { savePhoto, canSavePhoto, downloadFile } = await telegram(platform);
  const fetch = vi.fn();
  vi.stubGlobal('fetch', fetch);
  expect(canSavePhoto()).toBe(true);
  expect(await savePhoto(path, null)).toBe(true);
  const { publicBaseUrl } = await import('./links');
  expect(downloadFile).toHaveBeenCalledWith({ url: publicBaseUrl + path, file_name: 'kbtu-photo.jpg' }, expect.any(Function));
  expect(fetch).not.toHaveBeenCalled();
  downloadFile.mockImplementationOnce((_, cb) => cb(false));
  expect(await savePhoto(path, null)).toBe(false);
});

it('old Telegram offers no save and never attempts an anchor download', async () => {
  const { canSavePhoto, savePhoto, downloadFile } = await telegram('ios', 7.8);
  expect(canSavePhoto()).toBe(false);
  expect(await savePhoto(path, null)).toBe(false);
  expect(downloadFile).not.toHaveBeenCalled();
});

it.each([false, true])('the ready file reaches the share sheet synchronously (native: %s)', async (native) => {
  const share = vi.fn().mockResolvedValue(undefined), picture = file();
  const { canSavePhoto, savePhoto } = await browser({ canShare: () => true, share }, native);
  expect(canSavePhoto()).toBe(true);
  const result = savePhoto(path, picture);
  expect(share).toHaveBeenCalledWith({ files: [picture] }); // before awaiting anything
  expect(await result).toBe(true);
  share.mockRejectedValueOnce(Object.assign(new Error(), { name: 'AbortError' }));
  expect(await savePhoto(path, picture)).toBe(false);
});

it('an unprepared file never opens a sheet', async () => {
  const share = vi.fn();
  const { savePhoto } = await browser({ canShare: () => true, share });
  expect(await savePhoto(path, null)).toBe(false);
  expect(share).not.toHaveBeenCalled();
});

it('the iPhone app has no save without file sharing and never falls back on a rejected share', async () => {
  expect((await browser({}, true)).canSavePhoto()).toBe(false);
  vi.resetModules();
  const { savePhoto } = await browser({ canShare: () => true, share: vi.fn().mockRejectedValue(new Error('refused')) }, true);
  const objectUrl = vi.spyOn(URL, 'createObjectURL');
  await expect(savePhoto(path, file())).rejects.toThrow('refused');
  expect(objectUrl).not.toHaveBeenCalled();
});

it.each([false, true])('a browser downloads when the sheet is unavailable or refuses (refuses: %s)', async (refuses) => {
  vi.useFakeTimers();
  const click = vi.fn(), anchor = { href: '', download: '', click };
  vi.stubGlobal('document', { createElement: () => anchor });
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:photo');
  const revoke = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  const { savePhoto } = await browser(refuses ? { canShare: () => true, share: vi.fn().mockRejectedValue(new Error('refused')) } : {});
  expect(await savePhoto(path, file())).toBe(true);
  expect(anchor.href).toBe('blob:photo');
  expect(anchor.download).toBe('kbtu-photo.jpg');
  expect(click).toHaveBeenCalledOnce();
  vi.advanceTimersByTime(60_000);
  expect(revoke).toHaveBeenCalledWith('blob:photo');
});

it('uses only stored photo paths and preserves a held-photo signature', async () => {
  const { photoDownloadUrl } = await browser();
  expect(photoDownloadUrl(`media/ab/${'ab'.repeat(32)}.webp?k=existing`)).toBe(path.replace('?download=1', '?k=existing&download=1'));
  for (const src of ['blob:pending', 'https://other.test/photo.webp', 'media/forum-comments/ab/photo.webp', 'media/ab/../photo.webp']) {
    expect(photoDownloadUrl(src)).toBeNull();
  }
});

it('prepares a JPEG before the tap, passes cancellation and rejects failed or non-image responses', async () => {
  const { preparePhoto } = await browser();
  const fetch = vi.fn().mockResolvedValue(new Response('image', { headers: { 'Content-Type': 'image/jpeg' } }));
  vi.stubGlobal('fetch', fetch);
  const abort = new AbortController();
  const picture = await preparePhoto(path, abort.signal);
  expect(fetch).toHaveBeenCalledWith(path, { signal: abort.signal });
  expect(picture.name).toBe('kbtu-photo.jpg');
  expect(picture.type).toBe('image/jpeg');
  fetch.mockResolvedValueOnce(new Response('', { status: 404 }));
  await expect(preparePhoto(path, abort.signal)).rejects.toThrow('Photo unavailable');
  fetch.mockResolvedValueOnce(new Response('<html>', { headers: { 'Content-Type': 'text/html' } }));
  await expect(preparePhoto(path, abort.signal)).rejects.toThrow('Photo unavailable');
});
