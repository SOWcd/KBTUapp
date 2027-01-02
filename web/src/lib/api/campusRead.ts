// Bounded reads for the lazy campus screens, including the sticker lookup (a read expressed as POST).
// No retries here: the screen keeps its last answer and offers the next attempt.
import { authHeaders, call, inDemo } from './client';
import { ApiErr } from './errors';
import type { ApiError, LibState, LibTable, LibWall } from './types';
import { accountClosed, accountRequest } from '../state/recovery';
import { sheets } from '../state/sheets';

async function read<T>(path: string, body?: { code: string }, ms = 8000, publicRead = false): Promise<T> {
  const account = publicRead ? null : accountRequest(), controller = new AbortController();
  const abort = () => controller.abort();
  if (!publicRead && (accountClosed() || account?.aborted)) throw new ApiErr('forbidden', 'init_data');
  account?.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(abort, ms), method = body ? 'POST' : 'GET';
  try {
    return await Promise.race([
      new Promise<never>((_, reject) => controller.signal.addEventListener('abort', () => reject(new ApiErr('unavailable', 'network')), { once: true })),
      (async () => {
        if (!publicRead && inDemo()) return call<T>(method, path, body);
        const r = await fetch('/api' + path, {
          method, signal: controller.signal, cache: 'no-store',
          headers: publicRead ? {} : { ...authHeaders(), ...(body ? { 'Content-Type': 'application/json' } : {}) },
          body: body ? JSON.stringify(body) : undefined,
        });
        const data = await r.json().catch(() => null);
        if (controller.signal.aborted || !publicRead && (account?.aborted || accountClosed())) throw new ApiErr('forbidden', 'init_data');
        if (!r.ok) {
          const e = (data ?? {}) as ApiError;
          if (!publicRead) {
            if (r.status === 401 && e.message === 'web_session') dispatchEvent(new Event('kb:web-session-ended'));
            if (r.status === 403 && e.message === 'init_data') dispatchEvent(new Event('kb:initExpired'));
            if (r.status === 403 && e.message === 'consent') sheets.consent();
            if (r.status === 403 && e.message === 'banned' && data && 'reason' in data && 'contact' in data) dispatchEvent(new CustomEvent('kb:banned', { detail: data }));
          }
          throw new ApiErr(e.error ?? 'unavailable', e.message, data ?? {}, r.status);
        }
        if (!data) throw new ApiErr('unavailable', 'network');
        return data as T;
      })(),
    ]).then((data) => {
      if (!publicRead && (account?.aborted || accountClosed())) throw new ApiErr('forbidden', 'init_data');
      return data;
    });
  } catch (e) {
    throw e instanceof ApiErr ? e : new ApiErr('unavailable', 'network');
  } finally { clearTimeout(timer); account?.removeEventListener('abort', abort); }
}

export const library = () => read<LibState>('/library');
export const libTable = (code: string) => read<LibTable>('/library/table', { code });
export const mapRooms = () => read<{ rooms: Record<string, Record<string, number[]>> }>('/map/rooms');
export const libWall = (key: string) => read<LibWall>(`/library/screen/${encodeURIComponent(key)}`, undefined, 4000, true);
