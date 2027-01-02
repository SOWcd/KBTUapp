// Who is looking: the account from /api/me. Guests browse; any action goes through asStudent(),
// which opens the KBTU sign-in sheet and runs the action by itself after sign-in.
import { api, type Area, type Me, type OrgRef, type ReportLogEntry, type Settings } from '../api';
import { CONSENT_VERSION } from '../legal';
import { inApp } from '../native';
import { inTelegram, tg } from '../tg';
import { clearCache } from './cache';
import { asLink } from './intent';
import { accountRequest, cancelAccountRequests, recovery } from './recovery';
import { reloadExpiredSession } from './sessionExpiry';

// banned: the platform ban, why and whom to write; the app shows only that; policy: the version in force
// (the server's word: its forum part counts only with the forum on)
// board: the student forum (and the assistant, the event questions) is open to me; channel and tgComment are
// kept here too (a deleted Telegram comment of mine waits: App's moment)
export const session = $state({ me: null as Me | null, ready: false, verified: false, revoked: false, failed: false, banned: null as { reason: string | null; contact: string | null } | null, policy: CONSENT_VERSION, board: false, boardKnown: false, off: [] as Area[], channel: false, clubs: [] as OrgRef[] /* whom I may write as in the Forum */, tgComment: false,
  // Keep these apart from the smaller profiles returned by other account actions.
  mcOrg: null as number | null, recap: false, // (the recap's switch: this launch's word only, never the launch copy's)
  donate: '', terms: false, termsBy: null as number | null /* who accepted them in this launch: a /me asked before it says otherwise */, support: [] as NonNullable<Me['support']>,
  reportLog: null as { owner: number; entries: ReportLogEntry[] } | null,
  reportConsentRevision: 0, reportConsentBusy: false });

// Optimistic Settings switches survive a refresh that started before the PATCH finished.
const pendingSwitches: Partial<Record<SwitchKey, boolean>> = {};
const savedSwitches: Partial<Record<SwitchKey, boolean>> = {};
type SwitchKey = Exclude<keyof Settings, 'lang' | 'theme'>;
let saveQueue: Promise<unknown> = Promise.resolve();

/** Apply the switch immediately and keep the latest choice visible during refreshes and saves. */
export function saveSwitch(key: SwitchKey, on: boolean): Promise<boolean> {
  if (!session.me) return Promise.resolve(false);
  savedSwitches[key] ??= session.me.settings[key];
  session.me.settings[key] = on;
  pendingSwitches[key] = on;
  const save = saveQueue.then(async () => {
    if (pendingSwitches[key] !== on) return false;
    try {
      const next = await api.updateMe({ [key]: on });
      if (session.me && session.me.id !== next.id) { revoke(); return false; } // another account signed in from another tab
      if (pendingSwitches[key] === on) {
        delete pendingSwitches[key];
        delete savedSwitches[key];
      } else savedSwitches[key] = next.settings[key];
      if (session.me?.id === next.id && session.me.reports) next.reports = session.me.reports; // a concurrent consent save may be newer
      session.me = { ...next, settings: { ...next.settings, ...pendingSwitches } };
      return true;
    } catch (error) {
      if (pendingSwitches[key] === on) {
        delete pendingSwitches[key];
        if (session.me) session.me.settings[key] = savedSwitches[key] ?? !on;
        delete savedSwitches[key];
      }
      throw error;
    }
  });
  saveQueue = save.catch(() => {});
  return save;
}

export function forgetRecovery(tgId = tg.user?.id ?? session.me?.tg.id): void {
  recovery.invalidate(tgId);
  session.verified = false;
}
function revoke(expired = false) {
  // an expired Telegram sign-in is still this Telegram user: what the phone kept (the door's tickets) stays
  if (expired) session.verified = false; else forgetRecovery();
  cancelAccountRequests(true);
  session.me = null;
  session.reportLog = null;
  session.revoked = true;
  globalThis.dispatchEvent?.(new Event('kb:revoked')); // however it ended: what is held in memory goes (the assistant's conversations)
}
function banned(d: Record<string, unknown>) {
  clearCache(); // clear the snapshot before dropping the recovery scope
  forgetRecovery();
  cancelAccountRequests();
  session.banned = { reason: (d.reason as string | null) ?? null, contact: (d.contact as string | null) ?? null };
  session.reportLog = null;
}
if (typeof window !== 'undefined') {
  addEventListener('kb:banned', (e) => banned((e as CustomEvent).detail ?? {}));
  addEventListener('kb:signedOut', () => revoke());
  addEventListener('kb:web-session-ended', () => { if (!inTelegram && session.me) revoke(); });
  addEventListener('kb:initExpired', () => {
    if (!tg.initData) return;
    revoke(true);
    reloadExpiredSession(inTelegram, document.visibilityState === 'visible', () => location.reload());
  });
  addEventListener('storage', (e: StorageEvent) => {
    if ((e.key === recovery.accountKey || e.key === null) && recovery.lost()) revoke();
  });
}

let mine = 0; // the account the server named first: another one's answer (signed in from another tab) never lands on its screens
/** True once a fresh profile landed. A quiet failure keeps the current screen. */
export async function loadMe(quiet = false, withReportLog = false, initial?: Awaited<ReturnType<typeof api.me>>): Promise<boolean> {
  if (session.revoked) return false;
  const request = accountRequest(), previous = recovery.scope();
  const settingsAtStart = session.me?.settings;
  const reportRevision = session.reportConsentRevision;
  try {
    // The personal log lives in memory only. App saves session.me in its startup cache.
    const { reportLog, ...me } = initial ?? await api.me(withReportLog);
    if (request.aborted) return false;
    if (session.revoked || recovery.lost()) { revoke(); return false; }
    // (before the server's first word the screens are the last launch's copy's: this Telegram may have lost that account)
    if (tg.user?.id !== undefined && tg.user.id !== me.tg.id || (mine || session.me?.id || me.id) !== me.id) { revoke(); return false; }
    if (me.deleteAt) forgetRecovery(me.tg.id);
    else if (!recovery.superseded()) {
      if (!recovery.verify(me.tg.id, me.id, !!me.student, me.no)) { revoke(); return false; }
      if (previous && previous !== recovery.scope()) { revoke(); return false; }
      session.verified = true;
    }
    if (session.me && session.me.id === me.id) {
      me.settings = { ...(session.me.settings === settingsAtStart ? me.settings : session.me.settings), ...pendingSwitches };
    }
    const sameAccount = session.me?.id === me.id;
    const staleConsent = sameAccount && (session.reportConsentBusy || reportRevision !== session.reportConsentRevision);
    const consentGranted = !staleConsent && sameAccount && session.me?.reports?.consent === false && me.reports?.consent;
    if (staleConsent) me.reports = session.me?.reports;
    else if (!me.reports?.consent) session.reportLog = null;
    else if (reportLog) session.reportLog = { owner: me.id, entries: reportLog };
    else if (session.reportLog?.owner !== me.id) session.reportLog = null;
    session.mcOrg = me.mcOrg ?? null; session.recap = !!me.recap; mine = me.id;
    session.me = me; session.failed = false; session.banned = null; session.policy = me.consentNow ?? session.policy; session.board = !!me.board; session.off = me.off ?? []; session.channel = !!me.forumChannel; session.clubs = me.forumClubs ?? []; session.boardKnown = true; session.tgComment = !!me.tgComment; session.donate = me.donate ?? ''; session.terms = !!me.terms && session.termsBy !== me.id; session.support = me.support ?? [];
    if (consentGranted && !withReportLog) void loadMe(true, true);
    if (me.avatar) new Image().src = me.avatar; // the profile tab opens with its photo in place
    return true;
  } catch {
    if (recovery.lost()) { revoke(); return false; }
    if (!quiet && !request.aborted) session.failed = true;
    return false;
  } finally { session.ready = true; }
}

/** My running check-in, unless its event ended since the server said so. */
export const runningCheckin = (at = Date.now() / 1000) => { const c = session.me?.checkin; return c && c.until > at ? c : null; };

let loginHook: ((after: () => void, lock?: boolean) => void) | null = null;
export function setLoginHook(fn: (after: () => void, lock?: boolean) => void): void { loginHook = fn; }

// Microsoft's return link opens the app anew, and a phone may drop the page meanwhile: the action's closure is gone by
// then. `again` is the action as a start param (rc_<club>, newclub; intent.ts), kept on the phone and replayed after the
// sign-in; the sign-in sheet's heading reads it too
const AGAIN = 'kb-again', AGAIN_AGE = 30 * 60_000;
/** The bar's corner is KRI (Nav): the assistant open to me (BOARD) and I'm a student; else it is the map (a guest, BOARD
 *  off), and Afisha's header drops its own map button. */
export const kriCorner = (): boolean => kriOn() && !!session.me?.student;
/** Chess is open to me: a real student's account, not the store reviewer's, a staff or hand-made one, not on its way out. */
export const chessPlayer = (): boolean => {
  const me = session.me, s = me?.student;
  return !!s && !me!.demo && !me!.deleteAt && !s.manual && !s.studentId.startsWith('staff') && s.consent !== 'staff';
};
/** The chess challenges waiting for me: the Games tile's count, and the menu button's that holds it. */
export const gameInvites = (): number => (chessPlayer() ? session.me?.chessInvites ?? 0 : 0);
/** A deployment switches whole areas off (the server's ENABLE_*=0, named in GET /api/me `off`): their tabs and rows are
 *  not drawn. The server refuses their routes whatever the app shows. */
export const areaOn = (a: Area): boolean => !session.off.includes(a);
/** The assistant is open to me: the policy's section in force (BOARD) and the area on. */
export const kriOn = (): boolean => session.board && areaOn('assistant');
/** An event's place as lib/map eventPlace found it: without our map a room or a campus spot is plain text. */
export const onMap = <T extends { kind: string } | null>(p: T): T | null => (p && !areaOn('map') && (p.kind === 'room' || p.kind === 'campus') ? null : p);
// lock: the sheet fills the screen and can't be pulled or backed away until signed in (a check-in scan)
/** A guest in the iPhone app: reports and blocks there like a student (App Store 1.2, server apple.may_report). */
export const guestHere = (): boolean => inApp && !!session.me && !session.me.student && !session.me.demo;
export function asStudent(action: () => void, again?: string, lock = false): void {
  if (session.revoked || session.banned) return;
  if (session.me?.student || session.me?.demo) return action();
  signIn(action, again, lock);
}
/** The same sign-in and return intent, including an old student row still awaiting Microsoft confirmation. */
export function signIn(action: () => void, again?: string, lock = false): void {
  if (session.revoked || session.banned) return;
  recovery.write(recovery.scope(), AGAIN, JSON.stringify(again ?? null));
  loginHook?.(() => {
    if (session.revoked || session.banned) return;
    takeAgain();
    action();
  }, lock);
}
/** The action a guest wanted before the sign-in (half an hour at most). */
export function wanted(): string | null {
  const p = recovery.read<string>(recovery.scope(), AGAIN, AGAIN_AGE);
  return typeof p === 'string' ? p : null;
}
/** Signing in for its own sake (Profile's button) after a tap left alone: that tap is never carried out by itself, only opened. */
export function onlyOpen(): void {
  const p = wanted();
  if (p) recovery.write(recovery.scope(), AGAIN, JSON.stringify(asLink(p)));
}
/** The same, taken once. */
export function takeAgain(): string | null {
  const p = wanted();
  recovery.clear(recovery.scope(), AGAIN);
  return p;
}
