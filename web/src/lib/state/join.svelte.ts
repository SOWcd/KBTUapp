// The app's asks to come into its Telegram channel, its group and the Forum's channel (server logic/appchats.py: who is
// asked, how often, the switch that is off by default; screens/join draws them). /api/me's `join` is taken once a
// launch and kept: the server stops offering an ask the moment it is drawn, and the thing on the screen must not go
// out from under the eye with the next /api/me. One ask a launch: drawing one drops the other.
import type { Me } from '../api';

export const joinAsk = $state<Partial<NonNullable<Me['join']>>>({});
let taken = false;
/** a client's build has none of these chats */
export function takeJoin(j: Me['join']): void {
  if (!j || taken || __BRAND__) return;
  taken = true;
  Object.assign(joinAsk, j);
}
