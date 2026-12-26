// The timetable from pictures (server logic/timetable_photo.py): the pictures sent one after another, each read by the
// server into my draft; nothing reaches my week before the check screen's Save.
import { api, ApiErr } from './api';
import type { Key } from './i18n/index.svelte';
import { shrink } from './photoFile';
import { session } from './state/session.svelte';

export const PHOTO_YES = 'tt-p1'; // the server's version of tt.askText: reworded, both change and everyone is asked again
export const MOST_PICTURES = 6;

/** what stopped a picture, as its words */
export function pictureFail(e: unknown): Key {
  if (!(e instanceof ApiErr)) return 'tt.fail';
  if (e.code === 'unavailable' && e.message === 'network') return 'common.offline';
  return e.code === 'rate_limited' ? 'tt.limit' : e.code === 'bad_input' ? 'tt.bad' : 'tt.fail';
}

/** `yes`: I agreed a moment ago. `why`: the first picture that gave nothing, in words. A file the server can't open or a
 *  picture with no timetable doesn't stop the others; a limit or a silent server does. */
export async function readPictures(files: Blob[], yes: boolean, step: (i: number) => void, gone: () => boolean): Promise<{ ok: number; why: Key | null }> {
  let ok = 0, why: Key | null = null;
  for (const [i, file] of files.entries()) {
    if (gone()) break;
    step(i + 1);
    try {
      const { result } = await api.readSchedulePicture(await shrink(file), yes ? PHOTO_YES : '');
      if (session.me) session.me.timetablePhoto = true;
      if (result === 'ok') ok++;
      else why ??= `tt.${result}`;
    } catch (e) {
      if (e instanceof ApiErr && e.message === 'photo_consent' && session.me) session.me.timetablePhoto = false; // taken back elsewhere: the next tap asks
      else if (yes && e instanceof ApiErr && ['bad_input', 'rate_limited', 'unavailable'].includes(e.code) && e.message !== 'network' && session.me) session.me.timetablePhoto = true; // refused after my yes was written down
      why ??= pictureFail(e);
      if (!(e instanceof ApiErr && e.code === 'bad_input')) break;
    }
  }
  return { ok, why };
}
