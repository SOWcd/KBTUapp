import type { ComponentProps } from 'svelte';
import { api, ApiErr } from './lib/api';
import { once, seen } from './lib/greet';
import { t } from './lib/i18n/index.svelte';
import { askAfterTeamMark } from './lib/reports';
import { data, eventById, loadCredits, loadSchedule, studioChanged, toggleGoing } from './lib/state/data.svelte';
import { chunks, lazy, openDeepLink } from './lib/state/openers';
import { asStudent, loadMe, session, takeAgain } from './lib/state/session.svelte';
import { sheets } from './lib/state/sheets';
import { open, say, ui } from './lib/state/ui.svelte';
import { count } from './lib/stats';
import { haptic, inTelegram, tg } from './lib/tg';
import { time } from './lib/time';
import { burst } from './ui/burst';

// ---- deep links: ev_<id> (event), tk_<id> (my ticket), cl_<id> (club), jr_<id> (a club's applications), mg_<id> (an event's organizer screen),
// u_<id>_<code> (a profile: the QR on someone's badge; the code is for the door scanner),
// friends (Profile with the Friends sheet: the bot's request message), donate, sponsors (Made together at its Support section) ----
export function deepLink(p = tg.startParam, afterSignIn = false) {
  if (p === 'donate') { ui.tab = 'profile'; sheets.settings(p); return; }
  if (p === 'sponsors') { ui.tab = 'profile'; sheets.credits('support'); return; }
  if (p === 'verify') { sheets.login(); return; }
  if (p === 'afisha') { ui.tab = 'afisha'; return; }
  if (p === 'map') { sheets.map(); return; }
  if (p === 'awards') { ui.tab = 'profile'; asStudent(() => sheets.awards()); return; }
  if (p === 'feed') { ui.tab = 'afisha'; sheets.feed(); return; }
  if (p === 'exit') { sheets.map(undefined, true); return; } // the owner's "help me get out" link
  if (p === 'friends') { ui.tab = 'profile'; sheets.friends(); return; }
  if (p === 'me') { ui.tab = 'profile'; return; }
  if (p === 'apl') { ui.tab = session.channel ? 'forum' : 'profile'; if (session.me?.appeals) sheets.appeals(); return; } // the bot: SG answered my appeal   // the bot: "keep my account"
  if (p === 'ask') { ui.tab = 'profile'; if (session.me?.ask) sheets.askHuman(); return; } // the bot: my question to a person has an answer (old messages)
  if (p === 'cm') return; // the bot's "register" under a deleted Telegram comment: the comment's card is a launch moment (tgComment)
  if (p === 'lib') { ui.tab = 'profile'; if (session.me?.library) sheets.library(); return; } // the bot: my seat (a report, time running out) or the one I reported
  if (p === 'anthem') { sheets.anthem(); return; } // the volunteers' chat link: the anthem over the tab as it is, guests too
  if (p === 'android') { void lazy(() => import('./screens/sheets/AndroidTestSheet.svelte'), {}); return; } // the bot's android_test broadcast: become a tester of the app on Google Play
  if (p === 'capps') { sheets.admin(); return; }                              // the bot: a club to check
  if (p === 'achats') { sheets.adminChats(); return; }                        // the bot: suggested chats to check
  if (p === 'voices') { sheets.adminVoices(); return; }                       // the bot, to the creator: a line or an offer to help came
  if (p === 'newclub') { asStudent(() => sheets.createClub()); return; }      // the bot: my application's answer
  if (p === 'news') { ui.tab = 'afisha'; sheets.news(); return; } // every post: Afisha's "All"
  if (p === 'research') { if (session.channel) ui.tab = 'forum'; sheets.research(); return; }
  if (p === 'sched') {
    asStudent(() => {
      const schedule = loadSchedule(true);
      if (data.scheduleReady || data.schedule.length) void sheets.week();
      else void schedule.then(() => sheets.week());
    }, p);
    return;
  }
  if (p === 'rq') { asStudent(() => sheets.rosterRequests()); return; } // the bot: someone says they're in our DMP list
  if (p === 'people') { // the bot's "shall we name you?": Made together, and my answer's sheet over it while something there is mine
    ui.tab = 'profile';
    void Promise.all([loadCredits(), lazy(chunks.people, {})]).then(() => { if (data.credits?.mine) sheets.creditAsk(); });
    return;
  }
  if (p === 'clubs') { ui.tab = 'club'; return; } // the bot's "other clubs recruit now"
  if (p === 'chats') { // the bot's "your suggested chat is in the app": the chats directory
    ui.tab = 'club';
    void api.chats().then((c) => { data.chats = c; sheets.chats(c.all); }).catch(() => {});
    return;
  }
  // <prefix>_<arg>: one table (lib/state/openers.ts); a link the app doesn't know (cut, mistyped, or from something
  // since gone): said, not silently dropped (owner, Oct 30)
  if (!openDeepLink(p, { join: joinByLink, president: presidentByLink, msBack, checkIn, helpRun, takeDoor }, afterSignIn) && p) say(t('link.unknown'), 'thinking_face_3d');
}

// the app was closed while away at Microsoft (the page returns to plain Telegram): someone new types the student ID
// now, then what the guest wanted before signing in runs
// A scan of the big screen's QR: the server keeps it at once; a guest signs in (the sheet comes back to Telegram by
// itself) and the same scan again shows it counted (the server counted it at the sign-up already)
// The answer in the middle of the screen, not a toast (owner, Nov 10: guests at the door couldn't tell they were in)
type CheckinResultProps = ComponentProps<typeof import('./screens/sheets/CheckinResult.svelte').default>;
const ciResult = (props: Omit<CheckinResultProps, 'overlay'>) =>
  lazy(() => import('./screens/sheets/CheckinResult.svelte'), props);
async function checkIn(p: string, again = false): Promise<void> {
  try {
    const r = await api.qrCheckin(p);
    count('do.qr');
    const kind = r.done ? (r.left ? 'left' : r.again ? 'again' : 'done') : session.me?.student || r.already || r.flagged ? 'no' : 'wait'; // no: the event didn't take it (window, members only)
    if (kind === 'wait' && again) return;
    const text = r.team && !r.left ? t('ci.team') : r.already ? t('ci.already', { time: time(r.already) }) : r.flagged ? t('ci.flagged') : undefined; // a ticket used already, a receipt to check: the scanner
    void ciResult({ kind, title: r.title, event: r.event ?? null, text, onsign: () => asStudent(() => void checkIn(p, true), p, true) });
    // my data starts going into the clubs' reports here: their consent asked once, after the answer has settled (CheckinResult's 2.6 s)
    if (r.team && r.done && !r.left) setTimeout(askAfterTeamMark, 2800);
  } catch (e) {
    const own = e instanceof ApiErr && e.message === 'own';
    const early = e instanceof ApiErr && e.message === 'not_open' && typeof e.data.at === 'number' ? t('ci.notOpen', { time: time(e.data.at as number) }) : undefined; // a guest before the door
    void ciResult({ kind: !(e instanceof ApiErr) ? 'error' : own || early ? 'no' : e.code === 'closed' ? 'closed' : e.message === 'qr_old' ? 'old' : e.message === 'qr_not_in' ? 'notIn' : 'error', title: '', text: own ? t('ci.own') : early });
  }
}

async function takeDoor(token: string): Promise<void> {
  try { const s = await api.volTake(token); haptic.ok(); sheets.screens(undefined, undefined, s); }
  catch (e) {
    haptic.error();
    say(t(!(e instanceof ApiErr) ? 'common.error' : e.message === 'member' ? 'ledg.handNotMember' : e.code === 'not_found' || e.code === 'conflict' ? 'ledg.handDead' : 'common.error'), 'pleading_face_3d');
  }
}

// An organizer's helper QR: the event named first, then its QR on this phone. The way back after closing it: the capsule
async function helpRun(p: string): Promise<void> {
  try {
    let h = await api.qrHelper(p);
    if (!h.joined) {
      if (!(await sheets.ask({ title: t('scr.helpAsk', { title: h.title }), text: t('scr.helpText'), ok: t('scr.helpYes'), cancel: t('scr.keep') }))) return;
      h = await api.qrHelper(p, true);
      void loadMe(true); // the capsule: my way back to this QR
    }
    haptic.ok();
    sheets.helperQr(h.session, h.event, h.scanner);
  } catch (e) {
    haptic.error();
    say(!(e instanceof ApiErr) ? t('common.error') : e.code === 'closed' ? t('ci.closed') : e.message === 'qr' || e.message === 'qr_old' ? t('scr.helpOld') : t('common.error'), 'pleading_face_3d');
  }
}

// force: the Microsoft return's own call (its start param is ms_, nothing else to open)
export function msBack(force = false) {
  if (!inTelegram) return;
  // go_<id>: a guest's "I'm going" from before the sign-in, kept on the phone only (never a start param: a shared link
  // must not sign anyone up)
  const again = () => {
    const p = takeAgain(), go = p?.match(/^go_(\d+)$/);
    if (!go) { if (p) deepLink(p, true); return; }
    const id = Number(go[1]), st = eventById(id)?.my?.status;
    sheets.event(id);
    if (st !== 'going' && st !== 'hold' && st !== 'waitlist') toggleGoing(id, () => sheets.pay(id));
  };
  if (session.me?.msPending) sheets.login(again);
  else if (session.me?.student && (force || !tg.startParam)) again();
}

// an office's own people (DMP) are greeted as the team, once per phone, full screen (owner, Nov 17: the toast was missed):
// at the link that let them in (at once, then the link's own sheet), or as the launch's first moment after
const officeWelcome = () => import('./screens/sheets/OfficeWelcome.svelte');
// seen once it mounts; a chunk that fails to load still runs the link's own step (Codex review, Nov 17)
// DMP's list (me.dmpHi): the same hello, remembered on the server once they leave it (its button: Microsoft).
// From greet it is that moment itself (its promise holds the queue): ahead of the install offer on a first open
// Left here once but the server never heard it (offline): not again on this phone, and it's told again
export function teamHi(then?: () => void): Promise<unknown> | false {
  const d = session.me?.dmpHi, o = d ?? session.me?.memberships.find((m) => m.org.kind === 'office')?.org ?? session.me?.office, key = 'kb-hi2-o' + o?.id;
  const left = 'kb-dmp-left' + session.me?.id;
  if (d && seen(left)) { void api.dmpHi().catch(() => {}); return false; }
  if (!o || !d && seen(key)) return false;
  const done = d ? () => { once(left); void api.dmpHi().catch(() => {}); if (session.me) session.me.dmpHi = null; then?.(); } : then;
  return officeWelcome().then((m) => open(m.default, { org: o, ondone: done, shown: () => once(key) }), () => then?.());
}

function joinByLink(org: number, token: string) {
  const club = data.orgs.find((x) => x.id === org)?.name ?? '';
  asStudent(async () => {
    // already in it (my own club's link, shared or opened again): nothing to join
    const mine = session.me?.memberships.find((m) => m.org.id === org);
    if (mine) { say(t('join.already', { club: mine.org.name }), 'raising_hands_3d_default'); sheets.club(org); return; }
    if (!(await sheets.ask({ title: t('join.linkAsk', { club }), text: t('join.linkText'), ok: t('join.linkOk'), cancel: t('common.cancel') }))) return;
    try {
      const o = await api.acceptInvite(token);
      await loadMe(); studioChanged();
      haptic.ok(); if (!teamHi(() => sheets.club(o.id))) { say(t('join.linkDone', { club: o.name }), 'party_popper_3d'); sheets.club(o.id); }
    } catch { haptic.error(); say(t('join.linkDead'), 'pleading_face_3d'); sheets.club(org); } // used or old: the club, to apply there
  });
}

/** The admin's one-time President link: asked first; then the club is mine to lead, and Studio opens on it. */
function presidentByLink(org: number, token: string) {
  const club = data.orgs.find((x) => x.id === org)?.name ?? '';
  asStudent(async () => {
    if (!(await sheets.ask({ title: t('pres.ask', { club }), text: t('pres.text'), ok: t('pres.ok'), cancel: t('common.cancel') }))) return;
    try {
      const o = await api.acceptInvite(token);
      await loadMe(); studioChanged();
      haptic.ok(); burst(); if (!teamHi(() => toClub(o.id))) { say(t('pres.done', { club: o.name }), 'party_popper_3d'); toClub(o.id); }
    } catch { haptic.error(); say(t('join.linkDead'), 'pleading_face_3d'); }
  });
}

/** A club of mine: the Clubs tab with its Studio pushed over it. */
function toClub(org: number) { ui.tab = 'club'; sheets.studio(org); }
