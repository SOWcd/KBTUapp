// The app's asks to come into its Telegram channel, its group and the Forum's channel (server logic/appchats.py: who is
// asked, how often, the switch that is off by default; screens/join draws them). /api/me's `join` is taken once a
// launch and kept: the server stops offering an ask the moment it is drawn, and the thing on the screen must not go
// out from under the eye with the next /api/me. One ask a launch: drawing one drops the other.
import { api, type Me } from '../api';

export type JoinKind = 'channel' | 'group' | 'forum';
export const JOIN_URL: Record<JoinKind, string> = { channel: 'https://t.me/KBTUappNews', group: 'https://t.me/KBTUappTop', forum: 'https://t.me/KBTUappForum' };

export const joinAsk = $state<Partial<NonNullable<Me['join']>>>({});
let taken = false;
/** a client's build has none of these chats */
export function takeJoin(j: Me['join']): void {
  if (!j || taken || __BRAND__) return;
  taken = true;
  Object.assign(joinAsk, j);
}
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
