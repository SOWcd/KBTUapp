// The assistant's conversation (screens/assistant): it lives while the assistant is open; closed by my hand it is there if I
// open it again within AGAIN (a follow-up "and where is it?" needs the turn before), an answer's button that leads out
// keeps it for my return. Only in this page's memory, never stored (the server keeps no questions either).
import { untrack } from 'svelte';
import type { AssistReply, Id } from '../api';
import type { AssistStep } from '../api/types';
// an answer keeps its question (to send on 👎), the vote given and whether it was sent
export type Turn = { role: 'user' | 'assistant'; text: string } & Partial<Omit<AssistReply, 'text'>> & { q?: string; vote?: 'up' | 'down'; err?: boolean /* a failed call that may be tried again */;
  live?: AssistStep | 'writing' /* on its way: what the server is reading, then its words */; ms?: number /* how long it thought */; doing?: string /* that step in words (lib/i18n/kri.ts) */; stopped?: boolean /* cut short by me: no thumbs */ };
/** the card "Ask AI" was tapped on: its id goes with each question (the server reads its facts), the title is only shown */
export type AskCtx = { kind: 'event' | 'club'; id: Id; title: string };
type Conversation = { turns: Turn[]; ctx: AskCtx | null; draft: string /* typed, not sent */; hearing: number /* recordings being made or read into words */; busy: boolean; stop: ((gone?: boolean) => void) | null /* cuts the answer on its way; gone: nobody reads it any more */; doing: Set<string> /* the captions already shown while it worked */; kept?: boolean /* an answer's button closed its sheet: it waits for my return */; ended?: number /* closed by my hand, then: it waits AGAIN */; next?: Conversation /* where its unsent words went: a recording still being read lands there */ };
const blank = (ctx: AskCtx | null = null): Conversation => ({ turns: [], ctx, draft: '', hearing: 0, busy: false, stop: null, doing: new Set() });
const chat = $state<{ current: Conversation }>({ current: blank() });
export const AGAIN = 10 * 60_000;
/** opening the assistant from this card (or none) starts a new conversation: none yet, or another card's; from no card
 *  one that was kept is what I come back to, a card's too */
const fresh = (ctx?: AskCtx): boolean => {
  const c = chat.current;
  return !c.turns.length && !c.draft || (ctx ? c.ctx?.kind !== ctx.kind || c.ctx.id !== ctx.id : !!c.ctx && !c.kept)
    || c.ended !== undefined && Date.now() - c.ended > AGAIN;
};

const shown = new Map<Conversation, number>(); // the conversations open sheets hold, by how many (one leaving, one just opened)
/** the conversation in front of me: only its answers may tick, shake or open a sheet */
export const inSight = (c: Conversation): boolean => c === chat.current && shown.has(c);
/** one no sheet holds and none can come back to: its answer on its way stops (no work, haptics or sheets for nobody) */
const drop = (c: Conversation) => { if (c !== chat.current && !shown.has(c)) c.stop?.(true); };

/** What was typed or dictated there and not sent goes on in another conversation: once, whichever closes first. */
function pass(from: Conversation, to: Conversation): void {
  if (from.next || from === to) return;
  from.next = to;
  to.draft = [from.draft, to.draft].filter((s) => s.trim()).join('\n');
  to.hearing += from.hearing;
}

/** A recording made in this conversation is read (no words: dropped, or nothing heard): they join the draft wherever it
 *  is by now, whole; an account that ended meanwhile gets none. */
export function heard(from: Conversation, text = ''): void {
  let c = from;
  while (c.next) c = c.next;
  if (!c.hearing) return;
  c.hearing--;
  if (text) c.draft = `${c.draft.trim()} ${text}`.trim();
}

/** A mounted sheet keeps its own conversation while another one is above it. */
export function conversation(ctx?: AskCtx): Conversation {
  if (fresh(ctx)) {
    const old = chat.current;
    chat.current = blank(ctx);
    if (old.kept && old.ended === undefined) pass(old, chat.current); // no sheet shows it any more: its words not sent come along (not after I closed it)
    drop(old);
  }
  return chat.current;
}

export function rememberConversation(current: Conversation): void {
  const old = chat.current;
  chat.current = current;
  current.kept = false; current.ended = undefined;
  drop(old);
}

/** I closed the assistant: opened again within AGAIN it goes on (an answer on its way is there by then); later, a clean
 *  one starts and that answer stops. */
export function endConversation(current: Conversation): void {
  if (chat.current !== current) return;
  current.kept = true;
  current.ended = Date.now();
}

/** An answer's button closed the assistant: this conversation is there when I come back. One closed under another can't
 *  be come back to: its unsent words go to the one that can. */
export function keepConversation(current: Conversation): void {
  current.kept = true;
  untrack(() => pass(current, chat.current)); // (a leaving sheet's effect: what opens next is not its business)
}

/** a sheet showing this conversation, till the returned function is called (its unmount) */
export function holdConversation(current: Conversation): () => void {
  shown.set(current, (shown.get(current) ?? 0) + 1);
  return () => {
    const left = shown.get(current)! - 1;
    if (left) shown.set(current, left); else shown.delete(current);
    drop(current);
  };
}

// the account ended (signed out, banned, the web session over, another account on this phone): its answers stop, its
// words and its card leave the screen and the memory
if (typeof window !== 'undefined') for (const event of ['kb:signedOut', 'kb:web-session-ended', 'kb:banned', 'kb:revoked']) addEventListener(event, () => {
  for (const c of new Set([chat.current, ...shown.keys()])) { c.stop?.(true); c.turns.splice(0); c.draft = ''; c.hearing = 0; c.ctx = null; c.doing.clear(); }
});

/** The whole open conversation, even when the offer has left the model's six-turn history; never persisted. */
export const supportOffered = (current: Conversation): boolean => current.turns.some((m) => m.role === 'assistant' && (m.support || m.care));
