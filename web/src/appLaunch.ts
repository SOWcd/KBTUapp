import { offerDue } from './lib/androidTest';
import { api } from './lib/api';
import { classesLeft } from './lib/classes';
import { deskRegistry } from './lib/desk';
import { hiNow, nextUp, seen } from './lib/greet';
import { t, subjectOf } from './lib/i18n/index.svelte';
import { classEmoji } from './lib/i18n/subjects';
import { may } from './lib/perms';
import { data, loadAfisha, loadCredits, loadSupport, loadFriends, loadMyCard, loadNews, loadRegistry, loadVol, loadAppeals, loadLibrary, loadSg, loadAsks, loadHelpq, loadStudio, loadTeam, loadMeetups, loadMeetupSetup, phrase, skipped, classKey } from './lib/state/data.svelte';
import { loadMe, session } from './lib/state/session.svelte';
import { chunks, lazy, resumeGame, warm } from './lib/state/openers';
import { sheets } from './lib/state/sheets';
import { loadSubjects, subjReady } from './lib/state/subjects.svelte';
import { moment, open, overlays, say, ui } from './lib/state/ui.svelte';
import { count, launchedFrom } from './lib/stats';
import { haptic, inTelegram, onAndroid, onComputer, tg } from './lib/tg';
import { dayNo, nowTs, time } from './lib/time';
import { restoreAppCache } from './appCache';
import { deepLink, msBack, teamHi } from './appLinks';

export function prepareLaunch() {
  // Drop old navigation checkpoints, including per-copy keys in both sign-in modes.
  try {
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const key = localStorage.key(i);
      if (key && /^(?:kb-nav(?::\d+)?|kb-(?:web-)?recovery:\d+:[^:]*:kb-nav:[^:]*)$/.test(key)) localStorage.removeItem(key);
    }
  } catch { /* storage blocked */ }
  count(launchedFrom(tg.startParam));
}

export const idle = (fn: () => void) => { if ('requestIdleCallback' in window) requestIdleCallback(fn, { timeout: 4000 }); else setTimeout(fn, 500); };

const settingsList = () => import('./screens/profile/SettingsList.svelte'); // the settings under my lanyard (Me)
// a club's Studio pane and its Team are chunks: fetch them ahead, so they open in the tap's frame;
// the Feed, News, Friends and the settings list too (pages once, sheets now), so they open in the tap's frame
const warmPages = () => { [chunks.feed, chunks.news, chunks.friends, settingsList, chunks.people, chunks.photos, chunks.album, chunks.gallery].forEach(warm); if (session.me?.bigScreen) warm(chunks.screen); if (!session.me?.memberships.length) return; warm(chunks.studio); warm(chunks.team); };
// the subjects' list with the app (the Forum tab's row, my timetable's classes open their card in the tap's frame)
const warmSubjects = () => { if (subjReady()) idle(() => { void loadSubjects(); void import('./screens/subjects/Subjects.svelte'); void import('./screens/subjects/Subject.svelte'); }); };

function greet() {
  const team = teamHi();
  if (team) return team;
  const now = nowTs(), first = session.me?.student?.firstName;
  const slots = classesLeft(data.schedule, now).filter((x) => !skipped.has(classKey(dayNo(now), x.c)));
  const next = nextUp(now, slots, data.events, (c) => subjectOf(c) + (c.room ? ' · ' + c.room : ''), classEmoji);
  const hi = hiNow(now, first ? ', ' + first : '', next, time);
  if (hi) say(phrase(hi.key, hi.vars), hi.emoji);
}

export function loadMine() {
  if (session.me?.bigScreen || session.me?.memberships.some((m) => ['president', 'vice', 'head'].includes(m.role))) void loadMeetups();
  for (const m of session.me?.memberships ?? []) if (may(m, 'events') || m.role === 'head') void loadMeetupSetup(m.org.id);
  void loadFriends(); void loadMyCard(true); void loadNews(true); // StoryRow's refresh at the same launch joins it
  const club = session.me?.memberships.find((m) => m.org.id === ui.club) ?? session.me?.memberships[0];
  if (club) { void loadStudio(club.org.id); void loadTeam(club.org.id); }
  if (session.me?.oversee) void loadRegistry();
  if (session.me?.vol?.ledger) void loadVol();
  if (session.me?.appeals) void loadAppeals();
  if (session.me?.library) void loadLibrary();
  if (session.me?.appeals?.sg) void loadSg();
  if (session.me?.ask) void loadAsks();
  if (session.me?.ask?.staff) void loadHelpq();
}

// my own comment the bot deleted in the forum channel's Telegram group (the server knows me by the signed initData,
// not by the bot's button, startapp=cm): the first launch moment, the others wait behind it (owner, Nov 1)
export async function tgComment() {
  if (!session.tgComment) return;
  session.tgComment = false;
  const c = await api.tgComment().catch(() => null);
  if (c) return lazy(() => import('./screens/sheets/TgCommentSheet.svelte'), { c });
}
// each level is one launch moment; "First 500" isn't one: it's the lanyard's drop on the first Profile open (Hero)
export async function celebrate() {
  const me = session.me, next = me?.unlocked?.find((x) => x.code !== 'first50');
  if (!me || !next) return;
  const done = () => api.markUnlocked(next.code, next.level).then((r) => { if (session.me) session.me = { ...session.me, unlocked: r.unlocked }; moment(celebrate); }).catch(() => {});
  const a = (await api.person(me.id).catch(() => null))?.awards.achievements.find((x) => x.code === next.code && x.level > 0);
  if (!a) { void done(); return; }
  const m = await import('./screens/sheets/Unlock.svelte');
  open(m.default, { a, ondone: done });
}

const pcSheet = () => import('./screens/sheets/PcSheet.svelte');

// a computer: a sheet that the app is made for phones, with a code for the phone, until "continue on the computer"
// (never forbid; warn properly, not a toast)
function computerHint() {
  try { if (!onComputer || localStorage.getItem('kb-pc2')) return; } catch { return; }
  return lazy(pcSheet, { ok: () => { try { localStorage.setItem('kb-pc2', '1'); } catch { /* blocked: it asks again next time */ } } });
}

export const dmSheet = () => import('./screens/sheets/DmSheet.svelte');

type LaunchOptions = {
  gated: () => boolean;
  registryOpened: () => boolean;
  prebuild: () => void;
  warmChannel: () => void;
  warmNavigation: () => void;
  ready: () => void;
};

export function createLaunch() {
  // the home-screen app, offered once per phone (InstallSheet marks it shown): phones in Telegram only, (for everyone later) never on this
  // phone's first launch (the welcome, the sign-in and the policy come first) nor on a launch that came for something
  // (a deep link); the last of the launch's moments
  let hinted = false;
  // the bot can't write to them (they never opened its chat): on every launch until it can (owner, Nov 23: ~half the
  // users get no tickets or reminders); Telegram's own "allow messages" is one tap
  // a sheet that shows it (DmSheet: a plain question was closed unread), its chunk warmed with the first sheets
  let dmHinted = false;
  function dmHint() {
    if (dmHinted || !session.me || session.me.canDm || session.banned || session.revoked) return;
    dmHinted = true;
    return lazy(dmSheet, {});
  }
  function installHint() {
    if (hinted) return;
    if (!inTelegram || onComputer || tg.startParam || seen('kb-install')) return;
    hinted = true;
    return lazy(() => import('./screens/sheets/InstallSheet.svelte'), {});
  }

  // the launch's Afisha load answered (loadAfisha never rejects); set when launch starts
  let afishaDone!: () => void;
  const afishaIn = new Promise<void>((r) => (afishaDone = r));

  function start({ gated, registryOpened, prebuild, warmChannel, warmNavigation, ready }: LaunchOptions) {
    const restored = restoreAppCache();
    if (restored) setTimeout(() => moment(installHint)); // the last launch's word is enough to decide
    const cached = inTelegram && restored ? session.me : undefined; // still this after the load: the server's answer never came
    const account = inTelegram ? loadMe(false, true) : Promise.resolve();
    const afisha = loadAfisha();
    void afisha.then(afishaDone);
    // Warm the first event while the lists are on their way.
    warm(chunks.event);
    void account.then(() => {
      // Made together: Profile's row and its screen, ahead of any tap. Something of mine there and never answered:
      // the "show your name?" sheet once on this phone (owner, Nov 20: few open that screen, so ask at the door)
      // (after the Afisha's answer, in an idle moment: never beside the first screen's request)
      const settled = afishaIn.then(() => new Promise<void>((r) => idle(r)));
      const credits = settled.then(() => loadCredits());
      if (session.banned || session.revoked) return;
      void settled.then(() => { if (!session.banned && !session.revoked) void loadSupport(); });
      requestAnimationFrame(() => setTimeout(warmNavigation));
      // A Microsoft return without a start parameter can still carry a verified pending claim.
      const microsoftReturn = !!session.me?.msPending;
      // a game I'm still in: straight back into it (a sheet like a tap's: the launch's moments wait behind it)
      // (not on the last launch's copy: an /api/me that failed or was overtaken; not over a Microsoft return)
      const game = !microsoftReturn && resumeGame(session.me?.game, tg.startParam, session.failed || session.me === cached);
      if (inTelegram && !tg.startParam && session.me && !session.me.student?.ms && !microsoftReturn) {
        void api.msClaim('').then(async () => {
          await loadMe();
          if (session.banned || session.revoked) return;
          haptic.ok();
          if (session.me?.student?.ms) say(t('login.msDone'), 'sparkles_3d');
          msBack(true);
        }, () => {});
      }
      if (!tg.startParam && !microsoftReturn && !gated() && !session.tgComment && !overlays.length && !game) {
        // The greeting names the next class or event, so it still waits for the agenda.
        void afisha.then(() => { if (!session.banned && !session.revoked) moment(greet); });
      }
      if (tg.startParam) deepLink();
      else if (session.me?.msPending) msBack();
      void credits.then(() => {
        const v = data.credits?.version, k = `cr.asked.${v}`;
        if (data.credits?.mine?.consent !== null || data.credits?.mine == null || ui.gate) return;
        try { if (localStorage.getItem(k)) return; localStorage.setItem(k, '1'); } catch { return; }
        moment(() => sheets.creditAsk());
      });
      // the owner: Android people are offered the Google Play closed test on entry (no broadcast), once more 3 days on
      // if they closed it (lib/androidTest.ts); never once they've opened the installed app. Profile's row stays.
      if (onAndroid && inTelegram && !ui.gate && !session.me?.androidApp) {
        const due = offerDue();
        if (due === 'again') count('andr.again');
        if (due) moment(() => void lazy(() => import('./screens/sheets/AndroidTestSheet.svelte'), {}));
      }
      setTimeout(chunks.ticket, 1500); setTimeout(warmPages, 3000); setTimeout(warmChannel, 1800); setTimeout(warmSubjects, 3500); setTimeout(prebuild, 2500);
      if (!inTelegram && session.me && !session.me.student?.ms) sheets.login();
      // the launch's own moments, in this order, one at a time once the screen is free; the roster's queue up as it comes
      // DMP at a computer: its registry, wide, instead of the phone hint (once per launch; Back leaves it for the app)
      const desk = deskRegistry(session.me?.oversee, tg.startParam, inTelegram && onComputer);
      // asked again when its turn comes: opened by hand meanwhile (a slow start), it stays as the person left it
      if (inTelegram) { moment(tgComment); moment(desk ? () => { if (deskRegistry(session.me?.oversee, tg.startParam, inTelegram && onComputer, registryOpened())) sheets.registry(); } : computerHint); }
      ready(); setTimeout(() => { moment(celebrate); moment(installHint); moment(dmHint); });
    });
  }

  return { afishaIn, start };
}
