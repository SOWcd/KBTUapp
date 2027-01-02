import { afterEach, expect, it, vi } from 'vitest';
import { watchWall } from './libraryWall';

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it('keeps polling after a network failure, a stalled body and a 404 with no readable body', async () => {
  vi.useFakeTimers();
  const wall = { name: 'A', free: 1, total: 1, tables: [{ label: 'A1', seats: ['free'] }] };
  const goneBody = vi.fn(() => new Promise(() => {}));
  const request = vi.fn<typeof fetch>()
    .mockRejectedValueOnce(new Error('offline'))
    .mockImplementationOnce(async (_, init) => ({ ok: true, status: 200, json: () => new Promise((_, reject) => {
      const signal = init!.signal!;
      signal.addEventListener('abort', () => reject(signal.reason), { once: true });
    }) }) as Response)
    .mockResolvedValueOnce({ ok: false, status: 404, json: goneBody } as unknown as Response)
    .mockResolvedValueOnce(Response.json(wall));
  vi.stubGlobal('fetch', request);
  const show = vi.fn(), stop = watchWall('key', show);
  await vi.advanceTimersByTimeAsync(0);
  expect(show.mock.calls).toEqual([[undefined]]);
  await vi.advanceTimersByTimeAsync(8999);
  expect(request).toHaveBeenCalledTimes(2);
  expect(show).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(5001);
  expect(show.mock.calls).toEqual([[undefined], [undefined], [null]]);
  expect(goneBody).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(5000);
  expect(show).toHaveBeenLastCalledWith(wall);
  stop();
  expect(vi.getTimerCount()).toBe(0);
});
