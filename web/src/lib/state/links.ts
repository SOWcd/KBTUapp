// Deep links: ev_<id> (event), tk_<id> (my ticket), cl_<id> (club), jr_<id> (a club's applications), mg_<id> (an
// event's organizer screen), u_<id>_<code> (a profile: the QR on someone's badge; the code is for the door scanner),
// friends (Profile with the Friends sheet: the bot's request message), donate, sponsors (Made together at its Support
// section); and what they run: a QR check-in, a door handed over, a helper's QR, a club's invite, the Microsoft return.
import type { CiKind } from '../../screens/sheets/CheckinResult.svelte';
import { burst } from '../../ui/burst';
import { api, ApiErr } from '../api';
import { unreachable } from '../api/errors';
import { t } from '../i18n/index.svelte';
import { count } from '../stats';
import { inApp } from '../native';
import { haptic, inTelegram, tg } from '../tg';
import { data, loadAfisha, loadChats, loadSchedule, studioChanged } from './data.svelte';
import { loadCredits } from './lists';
import { mcTeamAllowed } from './mc.svelte';
import { toggleGoing, toggleSaved, toggleSub } from './going';
import { asLink } from './intent';
import { teamHi } from './moments';
import { recapOpen } from '../recapOpen';
import { chunks, lazy, openDeepLink } from './openers';
import { areaOn, asStudent, loadMe, session, takeAgain } from './session.svelte';
import { sheets } from './sheets';
import { say, ui } from './ui.svelte';

export const chessChallenges = () => import('../../screens/games/ChessChallenges.svelte');

/** A club of mine: the Clubs tab with its Studio pushed over it. */
function toClub(org: number) { ui.tab = 'club'; sheets.studio(org); }

export function deepLink(p = tg.startParam, afterSignIn = false) {
  if (p.startsWith('chess_')) return asStudent(() => chessChallenges().then((m) => m.openChessLink(p), () => {}), p);
  if (inApp && (p === 'donate' || p === 'sponsors')) { ui.tab = 'profile'; return; } // no donations in the iPhone app
  if (p === 'donate') { ui.tab = 'profile'; sheets.settings(p); return; }
  if (p === 'sponsors') { ui.tab = 'profile'; sheets.credits('support'); return; }
  if (p === 'mc') { if (areaOn('mc') && session.mcOrg) void sheets.mc(); return; }
  if (p === 'mc_apps') { asStudent(() => { if (mcTeamAllowed()) void sheets.mc(true); }, p); return; }
  if (p === 'verify') { sheets.login(); return; }
  if (p.startsWith('verify_')) { const to = asLink(p.slice(7)); asStudent(() => deepLink(to, true), to); return; } // from the browser (intent.ts verifyLink): confirmed here, then what they wanted there; asLink: a crafted verify_go_5 only opens the event
  if (p === 'afisha') { ui.tab = 'afisha'; return; }
  if (/^ux\w+$/.test(p)) return; // the first screen's look (lib/ux.ts reads it)
  if ((p === 'map' || p === 'exit') && !areaOn('map') || (p === 'sched' || p === 'schedcheck') && !areaOn('timetable')) return; // a link into an area switched off
  if (p === 'map') { sheets.map(); return; }
  if (p === 'awards') { ui.tab = 'profile'; asStudent(() => sheets.awards(), p); return; }
  if (p === 'feed') { ui.tab = 'afisha'; sheets.feed(); return; }
  if (p === 'exit') { sheets.map(undefined, true); return; } // the owner's "help me get out" link
  if (p === 'friends') { ui.tab = 'profile'; sheets.friends(); return; }
  if (p === 'me') { ui.tab = 'profile'; return; }
  if (p === 'apl') { ui.tab = session.channel ? 'forum' : 'profile'; if (session.me?.appeals) sheets.appeals(); return; } // the bot's old message: SG answered my appeal   // the bot: "keep my account"
  if (p === 'ask') { ui.tab = 'profile'; if (session.me?.ask) sheets.askHuman(); return; } // the bot: my question to a person has an answer (old messages)
  if (p === 'cm') return; // the bot's "register" under a deleted Telegram comment: the comment's card is a launch moment (tgComment)
  if (p === 'lib') { ui.tab = 'profile'; if (session.me?.library) sheets.library(); return; } // the bot: my seat (a report, time running out) or the one I reported
  if (p === 'slot') { ui.tab = 'profile'; if (session.me?.psych) sheets.psych(); return; } // the bot: my appointment in an hour (a link that never names the service)
  if (p === 'recap') { if (recapOpen()) sheets.recap(); return; } // the semester recap, a guest's too; closed: the app as it is
  if (p === 'anthem') { sheets.anthem(); return; } // the volunteers' chat link: the anthem over the tab as it is, guests too
  if (p === 'android') { void lazy(() => import('../../screens/sheets/PlaySheet.svelte'), {}); return; } // a link to the app on Google Play (the bot's android_test broadcast)
  if (p === 'bday') { ui.tab = 'profile'; asStudent(() => { if (session.me?.bday) void sheets.bday(); }, p); return; } // the bot's evening notice: my card has been signed
  if (p === 'pp') { ui.tab = 'profile'; if (areaOn('penpal')) asStudent(() => sheets.penpal(), p); return; } // the bot: paired, or a new message
  if (p === 'capps') { sheets.admin(); return; }                              // the bot: a club to check
  if (p === 'achats') { sheets.adminChats(); return; }                        // the bot: suggested chats to check
  if (p === 'voices') { sheets.adminVoices(); return; }                       // the bot, to the creator: a line or an offer to help came
  if (p === 'newclub') { asStudent(() => sheets.createClub(), p); return; }      // the bot: my application's answer
  if (p === 'news') { ui.tab = 'afisha'; sheets.news(); return; } // every post: Afisha's "All"
  if (p === 'research') { if (session.channel) ui.tab = 'forum'; sheets.research(); return; }
  if (p === 'schedcheck') { asStudent(() => { if (session.me?.timetablePhoto !== undefined) void sheets.schedCheck(); else void sheets.week(); }, p); return; } // the bot read my pictures
  if (p === 'sched') {
    asStudent(() => {
      const schedule = loadSchedule(true);
      if (data.scheduleReady || data.schedule.length) void sheets.week();
      else void schedule.then(() => sheets.week());
    }, p);
    return;
  }
  if (p === 'rq') { asStudent(() => sheets.rosterRequests(), p); return; } // the bot: someone says they're in our DMP list
  if (p === 'people') { // the bot's "shall we name you?": Made together, and my answer's sheet over it while something there is mine
    ui.tab = 'profile';
    void Promise.all([loadCredits(), lazy(chunks.people, {})]).then(() => { if (data.credits?.mine) sheets.creditAsk(); });
    return;
  }
  if (p === 'clubs') { ui.tab = 'club'; return; } // the bot's "other clubs recruit now"
  if (p === 'chats') { // the bot's "your suggested chat is in the app": the chats directory
    ui.tab = 'club';
    void loadChats(true).then((c) => c ?? loadChats(true)).then((c) => { if (c) sheets.chats(c.all); });
    return;
  }
  // <prefix>_<arg>: one table (lib/state/openers.ts); a link the app doesn't know (cut, mistyped, or from something
  // since gone): said, not silently dropped (owner, Oct 30)
  if (!openDeepLink(p, { join: (o, tk) => acceptLink(o, tk, false), president: (o, tk) => acceptLink(o, tk, true), msBack, checkIn, takeDoor }, afterSignIn) && p) say(t('link.unknown'), 'thinking_face_3d');
}

// the app was closed while away at Microsoft (the page returns to plain Telegram): someone new types the student ID
// now, then what the guest wanted before signing in runs
// A scan of a check-in QR (a roll call's, a club meetup's): the server keeps it at once; a guest signs in (the sheet
// comes back to Telegram by itself) and the same scan again shows it counted (the server counted it at the sign-up already)
// The answer in the middle of the screen, not a toast (owner, Nov 10: guests at the door couldn't tell they were in)
const ciResult = (props: { kind: CiKind; title: string; guests?: boolean; onsign?: () => void }) =>
  lazy(() => import('../../screens/sheets/CheckinResult.svelte'), props);
async function checkIn(p: string, again = false): Promise<void> {
  try {
    const r = await api.qrCheckin(p);
    count('do.qr');
    const kind = r.refused ? 'no' : r.done ? (r.left ? 'left' : r.again ? 'again' : 'done') : 'wait';
    if (kind === 'wait' && again) return;
    void ciResult({ kind, title: r.title, guests: r.guests, onsign: () => asStudent(() => void checkIn(p, true), p, true) });
  } catch (e) {
    void ciResult({ kind: !(e instanceof ApiErr) ? 'error' : e.message === 'not_open' ? 'early' : e.code === 'closed' ? 'closed' : e.message === 'qr_old' ? 'old' : e.message === 'qr_not_in' ? 'notIn' : unreachable(e) ? 'offline' : 'error', title: '' });
  }
}

async function takeDoor(token: string): Promise<void> {
  try { const s = await api.volTake(token); haptic.ok(); sheets.screens(s); }
  catch (e) {
    haptic.error();
    say(t(!(e instanceof ApiErr) ? 'common.error' : e.message === 'member' ? 'ledg.handNotMember' : e.code === 'not_found' || e.code === 'conflict' ? 'ledg.handDead' : 'common.error'), 'pleading_face_3d');
  }
}

// force: the Microsoft return's own call (its start param is ms_, nothing else to open)
export function msBack(force = false) {
  // (a plain browser confirms in Telegram, so nothing waits for it here)
  if ((session.me?.msPending || session.me?.msMove) && (inTelegram || inApp)) sheets.login(() => resume(true));
  else if (session.me?.student && (force || !tg.startParam)) resume(true);
}

/** What the guest wanted before signing in, after the page that held it is gone: its event, club or card opens. act: back
 *  from that very sign-in, so the tap itself is finished too; without it (a later launch, a sign-in from Profile) it stays one tap away. */
export function resume(act = false) {
  const p = takeAgain();
  if (!p) return;
  count('intent.complete');
  deepLink(act && /^(?:rc|iv)_/.test(p) ? p : asLink(p), true);
  const mine = act && p.match(/^(go|save|sub)_(\d+)$/);
  if (!mine) return;
  const id = Number(mine[2]);
  if (mine[1] === 'go') toggleGoing(id, () => sheets.pay(id), undefined, true);
  else if (mine[1] === 'save') toggleSaved(id, true);
  else if (data.orgs.some((o) => o.id === id)) toggleSub(id, true);
  else void loadAfisha().then(() => toggleSub(id, true)); // a cold launch: the clubs are still on their way
}

/** A club's invite link, asked first. `pres`: the admin's one-time President link: the club is mine to lead, and
 *  Studio opens on it; else the club's page. */
function acceptLink(org: number, token: string, pres: boolean) {
  const club = data.orgs.find((x) => x.id === org)?.name ?? '';
  const to = (id: number) => (pres ? toClub(id) : sheets.club(id));
  asStudent(async () => {
    // already in it (my own club's link, shared or opened again): nothing to join
    const mine = !pres && session.me?.memberships.find((m) => m.org.id === org);
    if (mine) { say(t('join.already', { club: mine.org.name }), 'raising_hands_3d_default'); sheets.club(org); return; }
    if (!(await sheets.ask({ title: t(pres ? 'pres.ask' : 'join.linkAsk', { club }), text: t(pres ? 'pres.text' : 'join.linkText'), ok: t(pres ? 'pres.ok' : 'join.linkOk'), cancel: t('common.cancel') }))) return;
    try {
      const o = await api.acceptInvite(token);
      await loadMe(); studioChanged();
      haptic.ok(); if (pres) burst();
      if (!teamHi(() => to(o.id))) { say(t(pres ? 'pres.done' : 'join.linkDone', { club: o.name }), 'party_popper_3d'); to(o.id); }
    } catch { haptic.error(); say(t('join.linkDead'), 'pleading_face_3d'); if (!pres) sheets.club(org); } // used or old: the club, to apply there
  }, `${pres ? 'pres' : 'join'}_${org}_${token}`);
}
