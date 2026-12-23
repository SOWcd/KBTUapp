// The launch's own moments (App queues them with ui.svelte.ts `moment`, one at a time once the screen is free): the
// greeting or the team's hello, a deleted Telegram comment, a new achievement level, the home-screen app, the bot's
// "allow messages".
import { api } from '../api';
import { classesOn } from '../classes';
import { termsOf } from '../academic';
import { hiNow, nextUp, once, seen } from '../greet';
import { subjectOf, t } from '../i18n/index.svelte';
import { classEmoji } from '../i18n/subjects';
import { schoolOf } from '../short';
import { inTelegram, onAndroid, onComputer, tg } from '../tg';
import { playInvite } from '../play';
import { dayNo, nowTs, time } from '../time';
import { classKey, data, phrase, skipped } from './data.svelte';
import { lazy } from './openers';
import { session } from './session.svelte';
import { moment, open, say } from './ui.svelte';
import { sheets } from './sheets';
import { offerWebPush, pushOfferable } from '../webpush.svelte';

const LOGIN_DAY = 'kb-login-day', PUSH_OFFERED = 'kb-push-offered';
let loginQueued = false;
/** Launch reminders share the sheet queue; actions that need sign-in still open it directly. */
export function webLoginHint() {
  if (loginQueued || inTelegram || !session.me || session.me.student?.ms || session.me.demo) return;
  try { if (localStorage.getItem(LOGIN_DAY) === String(dayNo(nowTs()))) return; } catch { return; }
  loginQueued = true;
  moment(() => {
    loginQueued = false;
    if (!session.me || session.me.student?.ms || session.me.demo || session.revoked || session.banned) return;
    try {
      const day = String(dayNo(nowTs()));
      if (localStorage.getItem(LOGIN_DAY) === day) return;
      localStorage.setItem(LOGIN_DAY, day);
    } catch { return; }
    return sheets.login();
  }, true);
}

export function webPushHint() {
  moment(() => {
    if (!session.me || session.me.demo || session.revoked || session.banned || !pushOfferable()) return;
    try { if (localStorage.getItem(PUSH_OFFERED)) return; } catch { return; }
    return offerWebPush(t('set.pushOffer'), () => {
      try { localStorage.setItem(PUSH_OFFERED, '1'); } catch { /* this launch still waits for the answer */ }
    });
  });
}

// an office's own people (DMP) are greeted as the team, once per phone, full screen (owner, Nov 17: the toast was missed):
// at the link that let them in (at once, then the link's own sheet), or as the launch's first moment after
const officeWelcome = () => import('../../screens/sheets/OfficeWelcome.svelte');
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
export function greet() {
  const team = teamHi();
  if (team) return team;
  const now = nowTs(), student = session.me?.student, first = student?.firstName;
  const today = classesOn(data.schedule, dayNo(now)).filter((x) => !skipped.has(classKey(dayNo(now), x.c)));
  const next = nextUp(now, today.filter((x) => x.e > now), data.events, (c) => subjectOf(c) + (c.room ? ' · ' + c.room : ''), classEmoji);
  const terms = __BRAND__ || !student ? [] : termsOf(student.studentId); // KBTU's calendar is for its students
  const hi = hiNow(now, first ? ', ' + first : '', next, time, today, terms, schoolOf(student?.school)?.slug);
  if (hi) say(phrase(hi.key, hi.vars), hi.emoji);
}

// my own comment the bot deleted in the forum channel's Telegram group (the server knows me by the signed initData,
// not by the bot's button, startapp=cm): the first launch moment, the others wait behind it (owner, Nov 1)
export async function tgComment() {
  if (!session.tgComment) return;
  session.tgComment = false;
  const c = await api.tgComment().catch(() => null);
  if (c) return lazy(() => import('../../screens/sheets/TgCommentSheet.svelte'), { c });
}
// each level is one launch moment; "First 500" isn't one: it's the lanyard's drop on the first Profile open (Hero)
export async function celebrate() {
  const me = session.me, next = me?.unlocked?.find((x) => x.code !== 'first50');
  if (!me || !next) return;
  const done = () => api.markUnlocked(next.code, next.level).then((r) => { if (session.me) session.me = { ...session.me, unlocked: r.unlocked }; moment(celebrate); }).catch(() => {});
  const a = (await api.person(me.id).catch(() => null))?.awards.achievements.find((x) => x.code === next.code && x.level > 0);
  if (!a) { void done(); return; }
  const m = await import('../../screens/sheets/Unlock.svelte');
  open(m.default, { a, ondone: done });
}

// the full app, offered in Telegram on phones: an Android phone gets the Google Play app (lib/play.ts: once, then again
// three weeks after it closes, until the person has opened the installed app), an iPhone the home-screen app (once per
// phone, InstallSheet marks it shown). Never on this phone's first launch (the welcome, the sign-in and the policy come
// first) nor on a launch that came for something (a deep link); the last of the launch's moments
let hinted = false;
// the bot can't write to them (they never opened its chat): on every launch until it can (owner, Nov 23: ~half the
// users get no tickets or reminders); Telegram's own "allow messages" is one tap
// a sheet that shows it (DmSheet: a plain question was closed unread), its chunk warmed with the first sheets
export const dmSheet = () => import('../../screens/sheets/DmSheet.svelte');
let dmHinted = false;
export function dmHint() {
  if (dmHinted || !session.me || session.me.canDm || session.me.demo || session.banned || session.revoked) return; // the store reviewer has no Telegram
  dmHinted = true;
  return lazy(dmSheet, {});
}
export function installHint() {
  if (hinted) return;
  if (onAndroid) {
    // no account yet (its answer failed) or the store's reviewer: no offer; storage blocked: never shown
    const who = { telegram: inTelegram, android: true, deepLink: !!tg.startParam, hasApp: !!session.me?.androidApp || !session.me || !!session.me.demo };
    let store: Storage;
    try { store = localStorage; } catch { return; }
    if (!playInvite(who, store)) return;
    hinted = true;
    return lazy(() => import('../../screens/sheets/PlaySheet.svelte'), {});
  }
  if (!inTelegram || onComputer || tg.startParam || seen('kb-install')) return;
  hinted = true;
  return lazy(() => import('../../screens/sheets/InstallSheet.svelte'), {});
}
