// The assistant's answer, live. Only its own chunk imports this: the start bundle doesn't carry it.
import { accountClosed, accountRequest } from '../state/recovery';
import { authHeaders, call, inDemo } from './client';
import { ApiErr } from './errors';
import type { AssistEvent, AssistReply, Id } from './types';

type AssistAsk = { q: string; history: { role: 'user' | 'assistant'; text: string }[]; said: string[]; context: { kind: 'event' | 'club'; id: Id } | undefined; supportOffered: boolean };

/** KRI's answer as it is written (POST /api/assistant/stream: one event a `data:` line, a blank line after each;
 *  `: ping` lines keep a quiet stream open). signal: Stop. The demo and a webview that can't read a stream take the
 *  plain call, and so does a refusal before the first event (call's own road for the error). A lost line or a server
 *  error may have used the question already: it throws, the question is never asked a second time. After Stop or the
 *  account's end nothing more of it reaches `on`; `done` is the last thing read. */
export async function assistantStream(body: AssistAsk, on: (e: AssistEvent) => void, signal: AbortSignal): Promise<void> {
  if (accountClosed()) throw new ApiErr('forbidden', 'init_data');
  const account = accountRequest(), own = new AbortController(), cut = () => own.abort();
  const why = () => signal.aborted ? new ApiErr('unavailable', 'stopped') : account.aborted ? new ApiErr('forbidden', 'init_data') : new ApiErr('unavailable', 'network');
  // the server pings every 10 s: a line quiet for 30 (a phone asleep, the network gone) is a lost one, not a spinner forever
  let idle: ReturnType<typeof setTimeout> | undefined;
  const wake = () => { clearTimeout(idle); idle = setTimeout(cut, 30_000); };
  const emit = (e: AssistEvent) => { if (own.signal.aborted) throw why(); on(e); if (own.signal.aborted) throw why(); };
  signal.addEventListener('abort', cut); account.addEventListener('abort', cut);
  try {
    const plain = inDemo() || !('body' in Response.prototype);
    if (!plain) wake();
    const r = plain ? null : await fetch('/api/assistant/stream', { method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: own.signal }).catch(() => null);
    if (own.signal.aborted) throw why();
    if (plain || r && !r.ok && r.status < 500) {
      clearTimeout(idle); // call has its own limit; Stop still ends the wait at once
      const stop = new Promise<never>((_, no) => own.signal.addEventListener('abort', () => no(why()), { once: true }));
      return emit({ type: 'done', answer: await Promise.race([call<AssistReply>('POST', '/assistant', body), stop]) });
    }
    if (!r?.ok || !r.body) throw new ApiErr('unavailable', 'network');
    const reader = r.body.getReader(), utf8 = new TextDecoder();
    let buf = '';
    for (;;) {
      const { done, value } = await reader.read();
      if (done) throw new ApiErr('unavailable', 'network'); // ended with no `done`: the line dropped
      wake();
      buf += utf8.decode(value, { stream: true });
      for (let i; (i = buf.indexOf('\n\n')) >= 0; buf = buf.slice(i + 2)) {
        if (!buf.startsWith('data:')) continue;
        const e = JSON.parse(buf.slice(5, i)) as AssistEvent | { type: 'error'; error: ApiErr['code']; message?: string };
        if (e.type === 'error') throw new ApiErr(e.error, e.message);
        emit(e);
        if (e.type === 'done') { void reader.cancel().catch(() => {}); return; } // a reset after it can't undo the answer
      }
    }
  } catch (e) {
    throw own.signal.aborted ? why() : e;
  } finally {
    clearTimeout(idle); signal.removeEventListener('abort', cut); account.removeEventListener('abort', cut);
  }
}
