// Lists read in the background so their pages open full: friends, the streak board, my card, the people of the app,
// Studio and Team, meetups, appeals, the help desk, the volunteers ledger, the registry.
import { api, ApiErr, type Id } from '../api';
import { close, overlays } from './ui.svelte';
import { loadMe, session } from './session.svelte';
import { data, warm, joinable, quiet } from './data.svelte';
import { people } from './cards';

/** A friendship changed (a request answered, a QR used): the Friends page and the Profile tab's dot catch up. */
export function friendsChanged(): void { people.clear(); void loadFriends(); void loadMe(); }

/** Friends, requests and where friends go, in the background (the speed rule: the page never waits for it); their faces
 * and the covers of where they go are fetched ahead too, so the page opens complete, not picture by picture. */
let friendsSeq = 0, friendsPuts = 0, friendsPutAt = 0;
export async function loadFriends(): Promise<void> {
  if (friendsPuts && Date.now() - friendsPutAt < 15_000) return; // a write on its way reads after itself; a hung one holds nothing
  const n = ++friendsSeq;
  if (!session.me?.student) { data.friends = null; return; }
  try {
    const f = await api.friends();
    if (n !== friendsSeq) return;
    data.friends = f;
    warm([...f.incoming, ...f.friends].slice(0, 16).map((r) => r.person.avatar), f.going.slice(0, 6).flatMap((e, i) => [e.cover?.thumb, i < 2 ? e.cover?.url : null]));
  } catch { /* the last copy stays */ }
}

/** Keep optimistic rows until the last pending write settles, then read the server's list. */
export function friendsWrite(sending: boolean): void {
  friendsSeq++;
  friendsPuts += sending ? 1 : -1;
  if (sending) friendsPutAt = Date.now();
  if (!friendsPuts) void loadFriends();
}

/** The app-wide streak board, in the background (the server keeps its ranking a few minutes); their faces fetched ahead. */
export const loadBoard = joinable(async () => {
  if (!session.me?.student) { data.board = null; return; }
  try {
    const b = (data.board = await api.streakBoard());
    warm(b.top.slice(0, 12).map((r) => r.person.avatar));
  } catch { /* the last copy stays */ }
});

/** My card (the Profile hero's numbers, the Awards page), in the background like friends. */
export const loadMyCard = joinable(async () => {
  const me = session.me;
  if (!me?.student) { data.myCard = null; return; }
  try { data.myCard = await api.person(me.id); } catch { /* the last copy stays */ }
});

/** A club's events for Studio and its people for Team, kept per club; the club in view loads with the app, the others
 * the first time they're picked; every visit refreshes quietly. */
export const loadStudio = (org: Id) => quiet(async () => { data.studio[org] = await api.orgEvents(org); });
export async function loadTeam(org: Id): Promise<void> {
  try { data.team[org] = await api.team(org); } catch { data.team[org] ??= []; /* the last copy stays; never an endless placeholder */ }
}
export const loadMeetupSetup = (org: Id) => quiet(async () => { data.meetupSetup[org] = await api.teamSetup(org); });

export async function loadMeetups(): Promise<void> {
  try {
    data.meetups = await api.screens();
  } catch { /* keep the last list */ }
}

/** The ledger is no longer mine to see (access taken back, unlinked, the switch off): the copy goes and every sheet of it closes. */
export function volGone(e: unknown): boolean {
  if (!(e instanceof ApiErr && (e.code === 'forbidden' || e.code === 'not_found'))) return false; // offline: the last copy stays
  data.vol = null;
  for (const o of overlays) if (o.props.vol) close(o.id, false);
  return true;
}

/** A queue the server no longer shows me (access taken back): the copy goes; offline it stays. */
const lostQueue = (e: unknown) => e instanceof ApiErr && e.code !== 'unavailable';

export const loadLibrary = () => quiet(async () => { data.library = await api.library(); });
export const loadAppeals = () => quiet(async () => { const r = await api.appeals(); data.appeals = r.items; data.solved = r.solved; });
export async function loadSg(): Promise<void> { try { data.sg = await api.sgQueue(); } catch (e) { if (lostQueue(e)) data.sg = null; } }
export const loadAsks = () => quiet(async () => { data.asks = (await api.myAsks()).items; });
export async function loadHelpq(): Promise<void> { try { data.helpq = await api.helpQueue(); } catch (e) { if (lostQueue(e)) data.helpq = null; } }
export async function loadVol(): Promise<boolean> { try { data.vol = await api.volLedger(); return true; } catch (e) { volGone(e); return false; } }
/** DMP's registry for this month (the overseers' main page), in the background; false when the server said no. */
export const loadRegistry = () => quiet(async () => { data.registry = await api.registry(0); void loadChatTrees(); });
export const loadChatTrees = () => quiet(async () => { data.chatTrees = await api.registryChats(); });

/** The people of the app. One read in flight for everyone who asks (the app's start, the bot's link, the screen); who is
 *  named changes with a person's own answer, so it is read again when the screen opens and when the app comes back
 *  (`fresh`: a copy this young will do). A reply that something newer has overtaken (a later read, my own answer) is
 *  dropped, and so is every reply while my answer is on its way: it may show me as I was. */
let creditsSeq = 0, creditsAt = 0, creditsPuts = 0, creditsFlight: Promise<void> | null = null;
export function loadCredits(fresh = 0): Promise<void> {
  if (creditsFlight) return creditsFlight;
  if (fresh && data.credits && Date.now() - creditsAt < fresh) return Promise.resolve();
  const n = ++creditsSeq;
  const flight = api.credits().then((c) => { if (n === creditsSeq && !creditsPuts) { data.credits = c; creditsAt = Date.now(); } }, () => {})
    .finally(() => { if (creditsFlight === flight) creditsFlight = null; });
  return (creditsFlight = flight);
}
/** Around my own answer (lib/credits.ts): `sending` as it leaves and again when it has settled. Each cuts off every
 *  read already on its way (older than my answer, or as old); once nothing of mine is pending the list is read anew,
 *  the only thing painted: the answer's own reply never is (a read may be newer than it). */
export function creditsAnswer(sending: boolean): Promise<void> {
  creditsSeq++; creditsFlight = null; creditsAt = 0;
  creditsPuts += sending ? 1 : -1;
  return sending || creditsPuts ? Promise.resolve() : loadCredits();
}
