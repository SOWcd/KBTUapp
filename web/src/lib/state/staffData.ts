// The staff's data: Admin's inbox and notifications, donations; the support totals (memory only).
import { api, type Inbox } from '../api';
import { loadMe, session } from './session.svelte';
import { staffStill, onStaffLoss } from './staffAccess.svelte';
import { inApp } from '../native';
import { data } from './data.svelte';
import { loadMyCard } from './lists';

/** Admin → Inbox and Done, the staff's (one request); the shield's number catches up with it. withStats: the admin's
 *  numbers too (the app's start and Admin opening; not after each decision) */
export async function loadInbox(withStats = false): Promise<void> {
  void loadDonations();
  if (session.me?.role !== 'admin' && session.me?.role !== 'moderator') { data.inbox = null; return; }
  const admin = staffStill('admin'), staff = staffStill('staff'); // an answer after the role went is not kept
  if (withStats && session.me.role === 'admin') api.adminStats().then((s) => { if (admin()) data.adminStats = s; }).catch(() => {});
  if (withStats && !data.staffMutes) loadStaffMutes();
  try {
    const inbox = await api.inbox();
    if (!staff()) return;
    data.inbox = inbox;
    const n = decisions(inbox);
    if (session.me && session.me.counters.inbox !== n) session.me.counters.inbox = n;
  } catch { /* the list keeps what it had */ }
}

/** The badge's number: real decisions only; a channel's draft (autoev) waits in its club's Studio, nobody's call (server inbox.count) */
export const decisions = (i: Inbox | null): number => i?.items.filter((x) => x.kind !== 'autoev').length ?? 0;

/** Admin → My notifications, staff only; a failure keeps what it had (the page offers a retry when it has nothing).
 *  An answer asked before a tap (mutedTap) is older than the switch: dropped. */
onStaffLoss((has) => {
  if (!has('admin')) { data.adminStats = null; data.donations = null; }
  if (!has('staff')) { data.inbox = null; data.staffMutes = null; data.researchRequests = null; }
  else if (!has('admin')) { data.inbox = null; void loadInbox(); } // a moderator's queue, without the admin's cards
});
let muteTaps = 0;
export const mutedTap = () => void muteTaps++;
export function loadStaffMutes(): void {
  if (session.me?.role !== 'admin' && session.me?.role !== 'moderator') return;
  const at = muteTaps, staff = staffStill('staff');
  data.staffMutesFailed = false;
  api.staffMutes().then((l) => { if (muteTaps === at && staff()) data.staffMutes = l; }).catch(() => (data.staffMutesFailed = !data.staffMutes));
}

let donationSeq = 0;
export async function loadDonations(): Promise<boolean> {
  const uid = session.me?.id, n = ++donationSeq, staff = staffStill('admin');
  if (!staff() || !session.me?.founder) { data.donations = null; return false; }
  try {
    const got = await api.donationQueue();
    if (n === donationSeq && staff() && session.me?.founder && session.me.id === uid) data.donations = got;
    return true;
  } catch { return false; }
}

/** Private totals live only in memory. A write invalidates older reads and refreshes the medal too. */
let supportSeq = 0, supportWrites = 0;
export async function loadSupport(): Promise<void> {
  const uid = session.me?.id, n = ++supportSeq;
  if (!uid || session.banned || session.revoked || inApp) return; // no donations in the iPhone app (App Store 3.1.1)
  const current = () => n === supportSeq && !supportWrites && session.me?.id === uid && !session.banned && !session.revoked;
  await Promise.allSettled([
    api.support().then((got) => { if (current()) data.support = got; }),
    api.sponsors().then((got) => { if (current()) data.sponsors = got; }),
  ]);
}
export function supportWrite(sending: boolean): void {
  supportSeq++; supportWrites += sending ? 1 : -1;
  if (!sending && !supportWrites) { void loadSupport(); void loadMyCard(); void loadMe(); }
}
