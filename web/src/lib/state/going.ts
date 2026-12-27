// Taps on an event or a club: Going, Save, Join, Follow, Leave, and asking for the bot's messages at the moments that pay off.
import { api, ApiErr, type Membership, type EventCard, type EventFull, type Id, type TeamPick } from '../api';
import { teamConsentOk, TEAM_CONSENT } from '../teamConsent';
import { t, i18n } from '../i18n/index.svelte';
import { coming, moment as afterOverlays, overlays, say, ui } from './ui.svelte';
import { queue } from '../moments';
import { asStudent, loadMe, session } from './session.svelte';
import { sheets } from './sheets';
import { onTeam } from '../perms';
import { canWriteAccess, haptic, inTelegram, requestWriteAccess } from '../tg';
import { count } from '../stats';
import { burst } from '../../ui/burst';
import { accountRequest } from './recovery';
import { eventById, confirmationPending, registrationRetries, put, cardFor, goingPending, goingBusy, phrase, errorText, eventDetails, writing, data, studioChanged, listTap } from './data.svelte';

/** A club member's link to an event (ev_<id>_<code>, "My link"): the code is kept on the phone, so a guest's sign-in
 *  in between doesn't lose it, and goes with the sign-up; the first link opened wins (the server keeps the first too) */
const REF_KEY = 'kb-ref';
const refs = (): Record<string, string> => { try { return JSON.parse(localStorage.getItem(REF_KEY) || '{}'); } catch { return {}; } };
export function keepRef(id: Id, code: string): void {
  const all = refs();
  if (!all[id]) try { localStorage.setItem(REF_KEY, JSON.stringify({ ...all, [id]: code })); } catch { /* blocked */ }
}
function lostReply(error: unknown): undefined {
  if (error instanceof ApiErr && error.code === 'unavailable') return undefined;
  throw error;
}
async function readRegistration(before: EventCard, account: AbortSignal): Promise<EventCard | undefined> {
  const id = before.id;
  try {
    while (!account.aborted) {
      const fresh = await api.event(id).catch(lostReply);
      if (account.aborted) break;
      if (fresh) {
        // Event details can carry private fields. Only its registration belongs on the cached card.
        return { ...(eventById(id) ?? before), my: fresh.my, taken: fresh.taken, status: fresh.status, freeLeft: fresh.freeLeft };
      }
      if (!confirmationPending(id)) say(t('tk.confirmPending'), 'pleading_face_3d');
      await new Promise<void>((resolve) => {
        const retry = () => { account.removeEventListener('abort', retry); resolve(); };
        registrationRetries.set(id, retry);
        account.addEventListener('abort', retry, { once: true });
      });
    }
  } finally { registrationRetries.delete(id); }
}
/** A receipt upload that failed with a lost reply ('unavailable'), or a resend the server refused as 'closed' because the
 *  first one already made the seat a ticket: the event read again, its card when the seat is a ticket by now. */
export async function paidMeanwhile(id: Id, error: unknown): Promise<EventFull | null> {
  if (!(error instanceof ApiErr && (error.code === 'unavailable' || error.code === 'closed'))) return null;
  const fresh = await api.event(id).catch(() => null);
  return fresh?.my?.status === 'going' && fresh.my.receipt === 'accepted' ? fresh : null;
}
const registered = (my: EventCard['my']) => my?.status === 'going' || my?.status === 'hold' || my?.status === 'waitlist';

/** A hold's deadline asks the server; a concurrent receipt or account change wins over the older read. */
export async function refreshHold(id: Id, current: () => boolean = () => true): Promise<EventFull | null> {
  const event = eventById(id), held = event?.my, account = accountRequest();
  if (held?.status !== 'hold' && !(event?.guestList && held?.status === 'going' && held.holdUntil && held.receipt === 'none')) return null;
  const fresh = await api.event(id);
  if (account.aborted || !current()) return null;
  const mine = eventById(id)?.my;
  // the ticket (the bot took the receipt) counts even if the list landed meanwhile with new cards, or the sheet would
  // stay open on a paid seat with "Release"; a seat given up here meanwhile stays given up
  const paid = fresh.my?.status === 'going' && fresh.my.receipt === 'accepted';
  if (paid ? mine?.status === 'cancelled' : mine !== held) return null;
  put(fresh);
  return fresh;
}

/** Rejoin a server-confirmed cancellation without ever toggling a newer paid ticket off. */
export function rejoinGoing(id: Id, onPaid?: (e: EventCard) => void): void { changeGoing(id, false, onPaid, undefined, true); }

// A guest's tap runs only after the sign-in, and meanwhile the same thing may be done elsewhere (a browser's guest goes on
// in Telegram): it only ever turns on, never off again (`only` below)
const guest = () => !session.me?.student && !session.me?.demo;

/** Going / cancel. Free → going (or waitlist when full); paid → 30-min hold and the payment sheet. */
/** team: a team event's way in (create, join by its link, 'solo'); left out, the app asks (sheets.teamPick) */
export function toggleGoing(id: Id, onPaid?: (e: EventCard) => void, team?: TeamPick | 'solo', only = guest()): void {
  changeGoing(id, false, onPaid, team, false, only);
}

/** Release stays a cancellation even if a refresh has already expired the hold. */
export function cancelGoing(id: Id): void { changeGoing(id, true); }

function changeGoing(id: Id, cancel: boolean, onPaid?: (e: EventCard) => void, team?: TeamPick | 'solo', rejoin = false, only = false): void {
  // a guest's "I'm going" finishes by itself after the sign-in, also when the app reopened from Microsoft
  asStudent(async () => {
    const before = await cardFor(id);
    if (!before || before.status === 'cancelled') return;
    if (rejoin && before.my?.status !== 'cancelled' || only && registered(before.my)) return;
    const leaving = cancel || registered(before.my);
    if (!leaving && onTeam(before, session.me?.memberships)) { haptic.tap(); say(t('event.team'), 'raising_hands_3d_default'); return; }
    if (!leaving) count('signup.tap'); // the questions below may each lose it: the funnel's tap -> done
    // a team event's sign-up is its teams consent: one who hasn't agreed (or took it back) is asked
    // first, every way in; a no signs nobody up. The waitlist isn't a sign-up yet: asked when it is a ticket.
    const fullNow = before.seats != null && before.taken >= before.seats;
    const agrees = !leaving && !!before.teamMax && !fullNow && !session.me?.teams?.consent;
    if (agrees && !(await sheets.ask({ title: t('tm.consentT'), text: t('tm.signupText'), ok: t('tm.signupOk'), cancel: t('common.cancel'),
      link: { label: t('tm.consentLink'), url: `${location.origin}/privacy?lang=${i18n.lang}` } }))) return;
    // the event needs a phone and none is kept: asked right here, sent with the same tap and kept
    const phone = !leaving && before.needsPhone && !session.me?.student?.phone
      ? await sheets.askText({ title: t('pd.ask'), text: t('pd.askText'), ok: t('event.go'), cancel: t('common.cancel'), placeholder: '+7 (707) 123 45 67', max: 18, tel: true })
      : undefined;
    if (phone === null) return;
    // the event's own questions: answered here, sent with the same tap (closed: no sign-up)
    const answers = !leaving && before.form?.length ? await sheets.answers(before.title, before.form) : undefined;
    if (answers === null) return;
    // Secret Santa (server santa.py): the wishlist, with the line that says who will see it (the feature's own consent)
    const wish = !leaving && before.santa
      ? await sheets.askText({ title: t('santa.title'), text: t('santa.askText'), ok: t('santa.join'), cancel: t('common.cancel'), placeholder: t('santa.wishPh'), max: 300 })
      : undefined;
    if (wish === null) return;
    // a team event (server evteams.py): make a team, or "I have no team"; a link's join came with the tap. A paid one
    // asks nothing: the captain pays first and makes the team after the receipt (the sheet's "Create team")
    const pick = !leaving && before.teamMax ? team ?? (before.price || fullNow ? undefined : await sheets.teamPick(before.title, before.teamMin ?? 2, before.teamMax)) : undefined;
    if (pick === null) return;
    if (pick && !agrees && !(await teamConsentOk())) return; // the teams' own consent, asked once: a no leaves me not signed up
    const joins = pick && pick !== 'solo' ? pick : undefined;
    if (rejoin && eventById(id)?.my?.status !== 'cancelled') return;
    if (goingPending.has(id)) return; // a second tap while the first is on its way
    goingPending.add(id);
    // a free event with nothing to ask and a seat left: going at once (the speed rule), the server's card settles it;
    // anything else (paid, full, a form) shows the button pressed until the answer
    const sure = !leaving && !before.price && !answers && !phone && !wish && !joins && (before.seats == null || before.taken < before.seats);
    const was = { my: before.my, taken: before.taken };
    if (sure) {
      // Rejoining gets a new code; a cancelled registration's old QR must not reappear.
      before.my = { ...(before.my ?? { cancelReason: null, holdUntil: null, checkedInAt: null, receipt: 'none' }), status: 'going', ticketCode: null };
      before.taken++;
      haptic.tap();
    } else goingBusy.add(id);
    listTap();
    let asked = false; // its questions changed since: the card gets the new ones
    try {
      const account = accountRequest();
      let after = await (leaving ? api.unregister(id) : api.register(id, refs()[id], phone, answers, joins, wish, agrees ? TEAM_CONSENT : undefined)).catch(lostReply);
      if (!after) {
        after = await readRegistration(before, account);
        if (!after) return;
        if (registered(after.my) === leaving) {
          put(after);
          if (!leaving) count('signup.fail');
          haptic.error(); say(t('common.error'), 'pleading_face_3d');
          return;
        }
      }
      if (!leaving) { count('do.signup'); count('signup.done'); if (wish) count('do.santa'); }
      if (phone && session.me?.student) session.me.student.phone = phone;
      if (after.teamsConsent !== undefined && session.me?.teams) session.me.teams.consent = after.teamsConsent; // the server's word
      put(after);
      const st = after.my?.status;
      if (leaving) { haptic.warn(); burst(true); say(phrase('say.cancel'), 'crying_face_3d'); }
      else if (st === 'going') { if (!sure) haptic.ok(); burst(false, undefined, after.emoji); say(phrase('say.going'), 'party_popper_3d'); }
      else if (st === 'waitlist') { haptic.tap(); say(phrase('say.wait'), 'pleading_face_3d'); }
      else if (st === 'hold') { haptic.tap(); say(phrase('say.hold'), 'sparkles_3d'); onPaid?.(after); }
      if (!leaving && st !== 'hold') setTimeout(() => void askDm(id), 1300);
    } catch (e) {
      if (sure) for (const card of [before, eventById(id)]) if (card) Object.assign(card, was);
      if (!leaving) count('signup.fail');
      haptic.error();
      say(errorText(e), 'pleading_face_3d');
      asked = e instanceof ApiErr && e.code === 'conflict' && e.message === 'answers';
    } finally { goingBusy.delete(id); goingPending.delete(id); listTap(); }
    if (asked) void eventDetails(id).catch(() => {});
  }, cancel ? undefined : 'go_' + id);
}

/** The bot can't write to someone who never opened it, and 38% of students got no notification at all (no bot chat, no
 *  push; report Dec 8). Asked when it pays off, once per moment on this device: Telegram's own "allow messages" (the
 *  server knows at once and sends this event's confirmation), outside it the home-screen app's push. `again`: a tap that
 *  asks for it (the ticket's "Turn on reminders"), never remembered. reach.<tg|web>.<ask|ok>.<moment> count it. */
export type Moment = 'signup' | 'friend' | 'join' | 'post' | 'comment';
const WHY = { signup: 'dm.why', friend: 'dm.whyFriend', join: 'dm.whyJoin', post: 'dm.whyReply', comment: 'dm.whyReply' } as const;
const PUSH = { signup: 'dm.push', friend: 'dm.pushFriend', join: 'dm.pushJoin', post: 'dm.whyReply', comment: 'dm.whyReply' } as const;
const askedHere = new Set<Moment>();
let dmBusy = false;
// A confirmed Forum action waits for the thread/composer and any later overlay to finish leaving.
// The promise holds the queue until Telegram answers; a hidden app never opens a permission dialog.
const replyMoment = queue(() => dmBusy || document.hidden || ui.gate || !!ui.busy || coming.n > 0 || overlays.length > 0);
export function askReplies(moment: 'post' | 'comment'): void {
  const uid = session.me?.id;
  if (!inTelegram || !uid || session.me?.settings.nForumComments === false || !canWriteAccess()) return;
  afterOverlays(() => new Promise<void>((resolve) => replyMoment(async () => {
    try { if (session.me?.id === uid) await askDm(undefined, false, moment); }
    finally { resolve(); }
  })), true);
}
export async function askDm(eid?: Id, again = false, moment: Moment = 'signup'): Promise<void> {
  if (!session.me || session.me.canDm || session.me.demo) return;
  const uid = session.me.id;
  const web = !inTelegram;
  if ((moment === 'post' || moment === 'comment') && (web || session.me.settings.nForumComments === false)) return;
  if (!web && !canWriteAccess()) return;
  // lazy: no web push in the start; the entrance outside Telegram has loaded it already. In Telegram nothing is awaited
  const push = web ? await import('../webpush.svelte').catch(() => null) : null;
  if (session.me?.id !== uid || session.me.canDm) return;
  if (web && !push?.pushOfferable()) return;
  const flag = moment === 'signup' ? 'kb-dm-asked' : `kb-dm-asked-${moment}`; // signup's own name from before Dec 9
  if (dmBusy || !again && askedHere.has(moment)) return;
  try { if (!again && localStorage.getItem(flag)) return; } catch { /* blocked */ }
  const ch = web ? 'web' : 'tg';
  const shown = () => {
    try { localStorage.setItem(flag, '1'); } catch { /* blocked */ }
    if (!again) { askedHere.add(moment); count(`reach.${ch}.ask.${moment}`); }
  };
  dmBusy = true;
  try {
    if (push) { shown(); if (await push.offerWebPush(t(PUSH[moment])) && !again) count(`reach.web.ok.${moment}`); return; }
    say(t(WHY[moment]), 'speech_balloon_3d');
    if (!(await requestWriteAccess(shown)) || session.me?.id !== uid) return;
    if (!again) count(`reach.tg.ok.${moment}`);
    try {
      const me = await api.dmOn(eid);
      if (session.me?.id !== uid) return;
      session.me = me; haptic.ok(); say(t('dm.on'), 'speech_balloon_3d');
    } catch { /* the next launch tells the server */ }
  } finally { dmBusy = false; }
}

/** A leaders meeting: "Can't make it" — the answer DMP sees; "I'll be there" is toggleGoing. */
export function declineInvite(id: Id, note?: string): void {
  asStudent(async () => {
    if (goingPending.has(id)) return;
    goingPending.add(id);
    try { put(await api.decline(id, note)); haptic.soft(); say(t('lead.declined'), 'waving_hand_3d_default'); }
    catch (e) { haptic.error(); say(errorText(e), 'pleading_face_3d'); }
    finally { goingPending.delete(id); }
  });
}

export function toggleSaved(id: Id, only = guest()): void {
  asStudent(() => writing(async () => {
    const e = await cardFor(id); if (!e || only && e.saved) return;
    const on = !e.saved;
    e.saved = on; // optimistic
    haptic.tap();
    if (on) burst(false, undefined, e.emoji); // "Save" with a purpose: a moment, and the bot reminds the day before
    try { await api.setSaved(id, on); data.kept++; say(phrase(on ? 'say.save' : 'say.unsave'), on ? 'sparkles_3d' : 'waving_hand_3d_default'); }
    catch { e.saved = !on; say(t('common.error'), 'warning_3d'); }
  }), `save_${id}`);
}

/** Apply to join, or withdraw a pending application after a question. The button answers at once. */
export function toggleJoin(id: Id): void {
  asStudent(() => writing(async () => {
    const o = [...data.orgs, ...data.small].find((x) => x.id === id); if (!o) return;
    const on = o.myRequest !== 'pending';
    if (on) count('join.tap');
    if (on && o.joinQuestions?.length) { sheets.joinApply(id); return; } // the club's own questions first
    // the only way in without a form of its own, and it pings the club's president: one question (a president's report)
    if (on && !(await sheets.ask({ title: t('join.applyAsk', { name: o.name }), ok: t('join.apply'), cancel: t('common.cancel') }))) return;
    if (!on && !(await sheets.ask({ title: t('join.withdrawAsk'), text: t('join.withdrawText'), ok: t('join.withdraw'), cancel: t('join.keep') }))) return;
    o.myRequest = on ? 'pending' : null;
    haptic.tap();
    try {
      Object.assign(o, await (on ? api.apply(id) : api.withdraw(id))); data.kept++;
      if (on) { count('join.sent'); setTimeout(() => void import('../marks').then((m) => m.askMarks()).then(() => askDm(undefined, false, 'join')), 1300); } // out of the start bundle
      say(phrase(on ? 'say.applied' : 'say.withdrawn'), on ? 'raising_hands_3d_default' : 'waving_hand_3d_default');
    } catch (e) {
      const closed = e instanceof ApiErr && e.code === 'closed';
      o.myRequest = on ? null : 'pending';
      if (on) count('join.fail');
      if (closed) o.recruiting = false;
      say(t(closed ? 'join.closed' : 'common.error'), 'pleading_face_3d');
    }
  }), `apply_${id}`); // signed in at Microsoft: back on the club
}

export function toggleSub(id: Id, only = guest()): void {
  asStudent(() => writing(async () => {
    const o = [...data.orgs, ...data.small].find((x) => x.id === id); if (!o || only && o.subscribed) return;
    const on = !o.subscribed;
    o.subscribed = on; o.subscribers += on ? 1 : -1;
    haptic.tap();
    try { await api.subscribe(id, on); data.kept++; if (on) count('do.follow'); say(phrase(on ? 'say.sub' : 'say.unsub'), on ? 'raising_hands_3d_default' : 'broken_heart_3d'); }
    catch { o.subscribed = !on; o.subscribers += on ? -1 : 1; say(t('common.error'), 'warning_3d'); }
  }), `sub_${id}`);
}

/** Leaving a club from the Clubs tab, what Team's Leave does: one confirm, then gone at once, back if the server says no. */
export async function leaveClub(m: Membership): Promise<void> {
  if (!(await sheets.ask({ title: t('team.leaveAsk', { club: m.org.name }), text: t('team.leaveText'), ok: t('team.leave'), cancel: t('common.cancel'), danger: true }))) return;
  const me = session.me; if (!me) return;
  me.memberships = me.memberships.filter((x) => x.org.id !== m.org.id);
  try { await api.removeMember(m.org.id, me.id); haptic.ok(); say(t('team.left'), 'waving_hand_3d_default'); studioChanged(); void loadMe(); }
  catch (e) {
    me.memberships = [...me.memberships, m];
    haptic.error(); say(e instanceof ApiErr && e.message === 'president' ? t('team.presLeave') : t('common.error'), 'warning_3d');
  }
}
