// Secret Santa's chat per game: reads and writes kept apart, so a read never undoes a write on its way.
import { api, ApiErr, type Id } from '../api';
import { data } from './data.svelte';

/** Secret Santa's chat of one game: read again whenever its page or a thread opens or the app comes back (the bot's
 *  push leads there); no polling. One read at a time per game. false: there is no chat for me any more (over, retired,
 *  out of the game): what the phone held of it is dropped at once. A network failure keeps what is shown. */
const santaReads = new Map<Id, { result: Promise<boolean>; invalidate: () => void }>();
const santaWrites = new Map<Id, Promise<unknown>>();
export function changeSantaChat(id: Id, change: () => Promise<void>): Promise<void> {
  santaReads.get(id)?.invalidate();
  const written = change();
  const pending = Promise.allSettled([santaWrites.get(id), written]);
  santaWrites.set(id, pending);
  void pending.then(() => { if (santaWrites.get(id) === pending) santaWrites.delete(id); });
  return written;
}

export function loadSantaChat(id: Id): Promise<boolean> {
  const read = santaReads.get(id);
  if (read) return read.result;
  let stale = false;
  const result = (async () => {
    do {
      // Keep the optimistic message or local closure until a read started after the writes settled.
      while (santaWrites.has(id)) await santaWrites.get(id);
      stale = false;
      try {
        const chat = await api.santaChat(id);
        if (!stale) data.santaChat[id] = chat;
      } catch (e) {
        if (e instanceof ApiErr && (e.code === 'not_found' || e.code === 'forbidden')) {
          delete data.santaChat[id];
          return false;
        }
      }
    } while (stale);
    return true;
  })().finally(() => santaReads.delete(id));
  santaReads.set(id, { result, invalidate: () => { stale = true; } });
  return result;
}
