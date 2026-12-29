import { beforeEach, expect, it, vi } from 'vitest';
import { ApiErr } from './api/errors';

const h = vi.hoisted(() => ({ read: vi.fn(), shrink: vi.fn(), session: { me: {} as { timetablePhoto?: boolean } } }));
vi.mock('./api', async () => ({ api: { readSchedulePicture: h.read }, ApiErr: (await import('./api/errors')).ApiErr }));
vi.mock('./photoFile', () => ({ shrink: h.shrink }));
vi.mock('./state/session.svelte', () => ({ session: h.session }));
import { readPictures } from './timetablePhoto';

const files = [1, 2, 3].map(() => new Blob(['x']));
const read = (yes = false, gone = () => false) => readPictures(files, yes, () => {}, gone);
beforeEach(() => { h.read.mockReset(); h.shrink.mockReset().mockImplementation(async (f: Blob) => f); h.session.me = { timetablePhoto: false }; });

it('sends the yes only when it was just given, and reads on past a picture that is no timetable', async () => {
  h.read.mockResolvedValueOnce({ result: 'ok' }).mockResolvedValueOnce({ result: 'not' }).mockResolvedValueOnce({ result: 'ok' });
  expect(await read(true)).toEqual({ ok: 2, why: 'tt.not' });
  expect(h.read.mock.calls.map((c) => c[1])).toEqual(['tt-p2', '', '']);
  expect(h.session.me.timetablePhoto).toBe(true);
  h.read.mockResolvedValue({ result: 'ok' });
  await read();
  expect(h.read.mock.calls.at(-1)![1]).toBe('');
});

it('stops at the limit and at a silent server, not at a file that will not open', async () => {
  h.read.mockRejectedValueOnce(new ApiErr('bad_input', 'picture')).mockRejectedValueOnce(new ApiErr('rate_limited'));
  expect(await read()).toEqual({ ok: 0, why: 'tt.bad' });
  expect(h.read).toHaveBeenCalledTimes(2);
  h.read.mockReset().mockRejectedValue(new ApiErr('unavailable', 'network'));
  expect(await read(true)).toEqual({ ok: 0, why: 'common.offline' });
  expect(h.read).toHaveBeenCalledTimes(1);
  expect(h.session.me.timetablePhoto).toBe(false);
});

it('a yes taken back elsewhere is asked for again; a closed sheet sends no more', async () => {
  h.session.me = { timetablePhoto: true };
  h.read.mockRejectedValueOnce(new ApiErr('forbidden', 'photo_consent'));
  await read();
  expect(h.session.me.timetablePhoto).toBe(false);
  h.read.mockReset();
  await read(false, () => true);
  expect(h.read).not.toHaveBeenCalled();
});


it('closing during compression sends neither the picture nor a fresh yes', async () => {
  let finish!: (file: Blob) => void;
  let gone = false;
  h.shrink.mockImplementationOnce(() => new Promise<Blob>((resolve) => { finish = resolve; }));
  const pending = read(true, () => gone);
  gone = true;
  finish(files[0]);
  expect(await pending).toEqual({ ok: 0, why: null });
  expect(h.read).not.toHaveBeenCalled();
  expect(h.session.me.timetablePhoto).toBe(false);
});
