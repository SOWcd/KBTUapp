// The app's asks to come into its Telegram channel, its group and the Forum's channel (server logic/appchats.py: who is
// asked, how often, and the switches). /api/me's older ask is taken once a launch and kept until drawn or answered.
import { api, type Id, type Me } from '../api';
import { eventById } from './data.svelte';
import { accountRequest } from './recovery';
import { session } from './session.svelte';
import { coming, open, overlays, toast, ui } from './ui.svelte';

export const joinAsk = $state<Partial<NonNullable<Me['join']>>>({});
let taken = false;
/** a client's build has none of these chats */
export function takeJoin(j: Me['join']): void {
  if (!j || taken || __BRAND__) return;
  taken = true;
  Object.assign(joinAsk, j);
}

type Signup = { id: Id; account: AbortSignal; until: number };
let signup: Signup | undefined;
let offered: AbortSignal | undefined;
let pending: Promise<boolean> | undefined;
const front = () => [...overlays].reverse().find((o) => !o.closing);

/** The confirmation has been put on screen. A paid event opening a ticket waits for Back from that ticket. */
export function joinAfterSignup(id: Id, ticket = false): Promise<boolean> {
  if (__BRAND__ || !session.me?.joinOffer || session.me.demo) return Promise.resolve(false);
  const account = accountRequest();
  if (offered === account) return Promise.resolve(false);
  signup = { id, account, until: Date.now() + 30 * 60_000 };
  return ticket ? Promise.resolve(false) : tryOffer(signup);
}

export function joinAfterTicket(id: Id): void {
  if (signup?.id === id && offered !== signup.account) void tryOffer(signup);
}

function tryOffer(next: Signup): Promise<boolean> {
  const attempt = offer(next);
  pending = attempt;
  void attempt.finally(() => { if (pending === attempt) pending = undefined; });
  return attempt;
}

/** An old ask becoming visible behind a returning ticket gives the post-signup moment its turn first. */
export async function olderJoinReady(): Promise<boolean> {
  for (let i = 0; i < 2 && pending; i++) await pending;
  return !pending;
}

async function offer(next: Signup): Promise<boolean> {
  const tab = ui.tab, parent = front()?.id, message = toast.id;
  const ready = () => {
    const event = eventById(next.id), top = front();
    return signup === next && Date.now() < next.until && !next.account.aborted && !session.revoked && !session.banned && !document.hidden &&
      !ui.gate && !coming.n && ui.tab === tab && top?.id === parent &&
      (!top || top.stat === 'sheet.feed' || top.stat === 'sheet.event' && top.props.id === next.id) &&
      toast.id === message && event?.status === 'published' &&
      event.my?.status === 'going' && !event.my.receiptFlags?.length;
  };
  // Let the success words be read, or the ticket's exit finish. A new tap, navigation or message can take the space.
  await new Promise<void>((resolve) => setTimeout(resolve, 1300));
  if (!ready()) return false;
  try {
    const { default: Sheet } = await import('../../screens/join/JoinSheet.svelte');
    if (!ready()) return false;
    const kinds = await api.joinOffer(next.id);
    if (!kinds.length) return false;
    offered = next.account;
    delete joinAsk.ask;
    delete joinAsk.forum;
    if (!ready()) return false;
    signup = undefined;
    open(Sheet, { kinds });
    return true;
  } catch {
    return false; // an extra invitation never turns a successful sign-up into an error
  }
}
