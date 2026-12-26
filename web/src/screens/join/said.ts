// What a drawn ask says back (lib/state/join.svelte.ts decides whether there is one): apart from it, so that only the
// decision ships with the start and this comes with the card or the sheet.
import { api } from '../../lib/api';
import { joinAsk } from '../../lib/state/join.svelte';

export type JoinKind = 'channel' | 'group' | 'forum';
export const JOIN_URL: Record<JoinKind, string> = { channel: 'https://t.me/KBTUappNews', group: 'https://t.me/KBTUappTop', forum: 'https://t.me/KBTUappForum' };

/** drawn before the person's eyes: one of their asks is spent, and this launch draws no other */
export function joinDrawn(kind: JoinKind): void {
  if (kind === 'forum') delete joinAsk.ask; else delete joinAsk.forum;
  void api.joinSaid(kind, 'show').catch(() => {});
}
/** their answer; after it the ask is gone for this launch whatever the server heard */
export function joinSaid(kind: JoinKind, what: 'go' | 'no' | 'push'): void {
  if (kind === 'forum') delete joinAsk.forum; else delete joinAsk.ask;
  void api.joinSaid(kind, what).catch(() => {});
}
