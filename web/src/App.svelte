<script lang="ts" module>
  import Ban from '@lucide/svelte/icons/ban';
  import { t } from './lib/i18n/index.svelte';
  import { openLink } from './lib/tg';

  export { banScreen };
</script>

<script lang="ts">
  // App shell: the tabs (one scrolling screen each; what used to be their other pages opens as a sheet), the capsule on
  // top, the nav at the bottom, one overlay stack for sheets. Telegram's Back button closes the top overlay.
  import { onMount, untrack, type Component } from 'svelte';
  import { setLucideProps } from '@lucide/svelte/context';
  import { ui, TABS, overlays, open, close, say, moment, backTo, goTab, here, type Tab } from './lib/state/ui.svelte';
  import { native, nativeTabs, nativeTickets } from './lib/native';
  import { session, loadMe, areaOn } from './lib/state/session.svelte';
  import { readCache } from './lib/state/cache';
  import { recovery } from './lib/state/recovery';
  import { channel, channelUnread, warmChannelFeeds, watchChannelVisit } from './lib/state/channel.svelte';
  import { loadSubjects, subjReady } from './lib/state/subjects.svelte';
  import { data, resetResearch, loadResearch, loadResearchRequests, loadAfisha, loadCredits, loadSupport, loadGallery, loadNews, loadInbox, eventTeamChunk, loadSkipped } from './lib/state/data.svelte';
  import { opened } from './lib/greet';
  import { visit } from './lib/helpus';
  import { nameOf } from './lib/short';
  import { sheets } from './lib/state/sheets';
  import { i18n } from './lib/i18n/index.svelte';
  import { backButton, haptic, inTelegram, on, onAndroid, onComputer, tg } from './lib/tg';
  import { deskRegistry } from './lib/desk';
  import { api, localize, onFail } from './lib/api';
  import { dayNo, nowTs, time } from './lib/time';
  import LoaderCircle from '@lucide/svelte/icons/loader-circle';
  import Smartphone from '@lucide/svelte/icons/smartphone';
  import Nav from './ui/Nav.svelte';
  import Capsule from './ui/Capsule.svelte';
  import { anthem } from './lib/state/anthem.svelte';
  import { TAB_ICON } from './ui/icons';
  import KbtuMark from './ui/KbtuMark.svelte';
  import Toast from './ui/Toast.svelte';
  import { warmMenu } from './ui/menu';
  import { feedChrome, unfeed } from './ui/chrome';
  import ListPage from './screens/afisha/List.svelte';
  import './lib/map'; // its place in the import order; warmMap is lib/state/tabs.svelte.ts's
  // after lib/map: imported before it, the map's place names (i18n/spots) became a chunk of their own at the start
  import { chunks, dropLazy, lazy, resumeGame, warm } from './lib/state/openers';
  import { chessChallenges, deepLink, msBack } from './lib/state/links';
  import { celebrate, dmHint, dmSheet, greet, installHint, tgComment } from './lib/state/moments';
  import { liveAt } from './lib/state/live';
  import { keepLaunchCopy, loadMine } from './lib/state/keep.svelte';
  import { idle, tabShell } from './lib/state/tabs.svelte';
  import { askSheet, loginSheet, registryWasOpened, setShellSheets } from './lib/state/shellSheets';
  import { CALLS, count, crashed, launchedFrom, painted } from './lib/stats';
  import { offerDue } from './lib/androidTest';
  // Telegram's own controls hold the top corners: the floating button has what the side pills have (ui/Assist), a chunk
  // of its own fetched once the first screen is in, never where the pills are
  let Assist = $state.raw<Component>();
  if (inTelegram) idle(() => void import('./ui/Assist.svelte').then((m) => { Assist = m.default; }, () => {}));
  let { standaloneBar: StandaloneBar }: { standaloneBar?: Component<{ back: boolean; tint?: string | null; theme?: 'light' | 'dark' }> } = $props();
  setLucideProps({ size: 22, strokeWidth: 2 }); // stroke 2 everywhere (the design system, Oct 30; was 1.9)

  // sheets reachable from anywhere: their openers are lib/state/openers.ts; the few that need the shell (login, ask,
  // askText, assistant, consent, registry, celebrate, deepLink) are set by lib/state/shellSheets.ts
  const settingsList = () => import('./screens/profile/SettingsList.svelte'); // the settings under my lanyard (Me)
  // Ask a signed-in student on each launch until they accept. Wait for the server's reply before acting on the cached seat.
  // A guest (never signed in, or the account just deleted) has nothing to accept: they agree when they sign in.
  let asked = $state(true);
  // offline, its chunk fails: the gate steps back (the app stays usable) and asks again on the next held action
  const consentGate = () => import('./screens/ConsentGate.svelte').catch((e) => { asked = false; say(t('common.error'), 'warning_3d'); throw e; });
  const gated = $derived(session.boardKnown && asked && !!session.me?.student && session.me.consentAccepted === false && !session.me.deleteAt);
  $effect(() => { ui.gate = gated; });
  // a club's Studio pane and its Team are chunks: fetch them ahead, so they open in the tap's frame;
  // the Feed, News, Friends and the settings list too (pages once, sheets now), so they open in the tap's frame
  $effect(() => { if (data.events.some((e) => e.teamMax) || data.past.some((e) => e.teamMax)) void eventTeamChunk().catch(() => {}); });
  const warmPages = () => { [chunks.feed, chunks.news, chunks.friends, settingsList, chunks.people, chunks.photos, chunks.album, chunks.gallery, chunks.search].forEach(warm); if (session.me?.bigScreen) warm(chunks.screen); if (!session.me?.memberships.length) return; warm(chunks.studio); warm(chunks.team); };
  // the forum's chunk and its feed with the app, so the tab opens full (the speed rule)
  const warmChannel = () => { if (!session.channel) return; void loadPage('forum').catch(() => {}); warmChannelFeeds(); warm(chunks.research); warm(chunks.researchForm); warm(chunks.researchPropose); };
  // the subjects' list with the app (the Forum tab's row, my timetable's classes open their card in the tap's frame)
  const warmSubjects = () => { if (subjReady()) idle(() => { void loadSubjects(); void import('./screens/subjects/Subjects.svelte'); void import('./screens/subjects/Subject.svelte'); }); };
  setShellSheets(() => { asked = true; void loadMe(); });
  // the iPhone app already open: a tapped notification's "start" arrives as kb:open (ios/, its launch: ?startapp)
  $effect(() => {
    const open = (e: Event) => { const p = (e as CustomEvent<unknown>).detail; if (typeof p === 'string' && p) deepLink(p); };
    addEventListener('kb:open', open);
    return () => removeEventListener('kb:open', open);
  });
  const rosterWelcome = () => import('./screens/sheets/RosterWelcome.svelte'), rosterAsk = () => import('./screens/sheets/RosterAsk.svelte');

  // ---- the Clubs tab: one feed for everyone; a club of mine opens its Studio pushed over it (round 5) ----
  // the bar's tabs: the forum only where the server opened it (FORUM_CHANNEL; its policy section in force)
  const tabs = $derived(TABS.filter((k) => k !== 'forum' || session.channel && areaOn('forum')));
  $effect(() => { if (session.boardKnown && !session.channel && ui.tab === 'forum') ui.tab = 'afisha'; }); // the server's word, not the launch copy's
  $effect(() => {
    const uid = session.boardKnown ? session.me?.id : null, blocked = session.banned || session.revoked;
    untrack(() => {
      resetResearch();
      if (uid && !blocked) { if (session.channel) void loadResearch(); void loadResearchRequests(); }
    });
  });
  const forumViewer = $derived(!session.banned && !session.revoked && session.boardKnown && session.channel ? session.me?.id : null);
  $effect(() => { if (forumViewer) return watchChannelVisit(); });
  const skipAccount = $derived(session.verified && !session.banned && !session.revoked ? session.me?.id : null);
  $effect(() => {
    const account = skipAccount;
    untrack(() => loadSkipped(account ? recovery.scope() : null));
  });
  // a role changes a tab's content, never its name
  const TAB_LABEL: Record<Tab, () => string> = { afisha: () => t('tab.afisha'), forum: () => t('tab.forum'), club: () => t('page.clubs'), profile: () => t('tab.profile') };
  const TAB_DOT: Record<Tab, () => boolean> = {
    afisha: () => (session.me?.counters.unreadBroadcasts ?? 0) > 0, forum: () => ui.tab !== 'forum' && channelUnread(), club: () => false,
    profile: () => { const me = session.me; return !!(me && (me.counters.friendRequests || me.chessInvites || me.counters.inbox)); },
  };
  // the iPhone app: its own tab bar in place of Nav's tabs, and my tickets kept for the door without a network (native.ts)
  $effect(() => { if (native.has('tabs')) nativeTabs(tabs.map((k) => ({ id: k, title: TAB_LABEL[k](), dot: TAB_DOT[k]() })), ui.tab, gated || !!session.banned || !!session.revoked, goTab); });
  $effect(() => { if (!session.me?.demo && native.has('tickets') && data.eventsReady && !data.error) nativeTickets([...data.events, ...data.opened], i18n.lang); });
  // which tabs are built and drawn, their pages' chunks, the one left in the crossfade (lib/state/tabs.svelte.ts)
  const shell = tabShell(() => tabs);
  const { pages, built, pageReady, loadPage, prebuild } = shell;
  onFail.fn = (kind, route) => { count(`api.${here()}.${kind}`); if (kind !== 'consent' && kind !== 'expired' && CALLS.has(route)) count(`call.${route}.${kind}`); };
  addEventListener('error', (e) => crashed(here(), e.error ?? e.message));
  addEventListener('unhandledrejection', (e) => crashed(here(), e.reason));
  // the app's open time ends at the first frame drawn with the first tab built and something to show (the copy or the server)
  let measured = false;
  $effect(() => { if (measured || !built[ui.tab] || !pageReady(ui.tab) || !session.ready || !data.eventsReady) return; measured = true; requestAnimationFrame(() => setTimeout(painted)); });
  // the capsule says what the top overlay is; a closing one lets go at once, so it morphs back with the exit.
  // It takes that overlay's own theme too (the map's switch), so it never sits light on a dark map.
  // The top overlay that speaks decides (a Pane at rest is quiet but still the top: the capsule never names the page
  // under it); a menu or an Ask says nothing and lets the one below speak.
  const capOf = $derived([...overlays].reverse().find((o) => !o.closing && (o.title || o.quiet)));
  // over the Feed the capsule turns into tinted dark glass (chrome.ts); a titled overlay over it (the map, a sheet) takes
  // the normal chrome (owner's video, Oct 25: the map's capsule kept the Feed's tint)
  $effect(() => { feedChrome(capOf?.feed ? 1 : 0, 'opacity 220ms ease'); });
  // a full-screen overlay on top (the map): no capsule of ours over it (owner, Nov 26); it lets go at once on closing
  const bare = $derived(!![...overlays].reverse().find((o) => !o.closing)?.bare);
  const bareTheme = $derived(overlays.find((o) => !o.closing && o.bare && o.theme)?.theme);

  // ---- live capsule: an event today you're going to, or a class within the next hour ----
  let clock = $state(nowTs());
  const live = $derived(liveAt(clock));

  // the capsule is always there and always says where you are and what's happening (owner, Oct 30: never an empty pill,
  // it answers every tap): the busy word, else the top overlay's name, else the tab's (the live status wins on a tab)
  // the live status takes the capsule only once the person rests: a tap or a tab switch brings the tab's name back
  // (owner, Nov 9: it never answered the tabs)
  // 2.5 s after the finger lifts (owner, Nov 11: 5 s felt slow): time to read the tab's name, no longer; never while
  // a finger is down (a long scroll)
  let resting = $state(false), restTimer: ReturnType<typeof setTimeout>;
  const REST_MS = 2500;
  // a tap on the capsule itself is not activity: it would swap the live status for the tab's name under the finger
  // and the tap would open nothing (owner, Nov 11)
  const poke = (e: Event) => { if ((e.target as Element | null)?.closest?.('.cap-theme')) return; resting = false; clearTimeout(restTimer); };
  const rest = () => { clearTimeout(restTimer); restTimer = setTimeout(() => (resting = true), REST_MS); };
  $effect(() => {
    rest();
    const o = { capture: true, passive: true };
    // touchend, not pointercancel: a touch scroll cancels the pointer as it starts, the finger still down
    const ends = ['pointerup', 'touchend', 'touchcancel'];
    addEventListener('pointerdown', poke, o); for (const e of ends) addEventListener(e, rest, o);
    return () => { removeEventListener('pointerdown', poke, o); for (const e of ends) removeEventListener(e, rest, o); clearTimeout(restTimer); };
  });
  // the capsule holds a check-in from /me alone: finished or taken away elsewhere, only asking again lets it go
  const holdingCheckin = $derived(!!session.me?.checkin);
  $effect(() => {
    if (!holdingCheckin) return;
    const id = setInterval(() => { if (!document.hidden) void loadMe(true); }, 60_000);
    return () => clearInterval(id);
  });
  const capTitle = $derived(ui.busy || (capOf ? (capOf.mark ? null : capOf.title) : live && (resting || onComputer || live.kind === 'checkin') ? null : TAB_LABEL[ui.tab]()) || null);
  // a spinner while a tap's work runs; a view that forgot its own icon gets the app's mark (Sparkles is the assistant's alone)
  const capIcon = $derived(ui.busy ? LoaderCircle : capOf ? (capOf.icon ?? KbtuMark) : TAB_ICON[ui.tab]);

  // ---- Back button: closes the top overlay ----
  const showBack = $derived(!session.banned && !session.revoked && ((!gated && overlays.some((o) => !o.closing)) || !!backTo.fn));
  $effect(() => { if (showBack) backButton.show(); else backButton.hide(); });
  $effect(() => {
    if (!session.banned && !session.revoked) return;
    untrack(() => {
      dropLazy(); overlays.splice(0); backTo.fn = null;
      data.support = null; data.sponsors = null; data.donations = null;
    });
  });

  // ---- the clubs' rosters: joined from DMP's list (a toast each, once), the welcome before the KBTU sign-in,
  // a row under another name; each sheet once per launch, after the start's own moments ----
  const rosterShown = new Set<string>();
  $effect(() => {
    const r = session.me?.roster;
    if (!booted || !r) return;
    untrack(() => {
      if (r.joined?.length) {
        r.joined.forEach((j, i) => setTimeout(() => { haptic.ok(); say(j.title ? t('ro.joined', { org: nameOf(j.org), title: j.title }) : t('ro.joinedPlain', { org: nameOf(j.org) }), 'party_popper_3d'); }, 600 + i * 2200));
        void api.rosterSeen().catch(() => {});
        if (session.me) session.me.roster = { ...r, joined: [] };
      }
      const key = r.welcome?.length ? 'welcome' : r.ask?.length ? `ask:${r.ask[0].id}` : '';
      if (!key || rosterShown.has(key)) return;
      rosterShown.add(key);
      // a launch moment: after whatever the start shows (the computer hint, ...) and after the policy gate, once nothing else is open
      moment(() => (r.welcome?.length ? lazy(rosterWelcome, { spots: r.welcome }) : lazy(rosterAsk, { row: r.ask![0] })), true);
    });
  });

  // ---- greeting ----
  opened(nowTs()); // every launch counts for "welcome back", a deep link's too
  idle(() => visit(dayNo(nowTs()))); // and for the one-time help ask (lib/helpus: this phone's days, kept on it), after the first paint


  const { visibility, online } = keepLaunchCopy(() => booted);

  // The API and cache already translate the first load. Walk the reactive stores only when the language changes.
  let localizedLang = untrack(() => i18n.lang);
  $effect(() => {
    const lang = i18n.lang;
    if (lang === localizedLang) return;
    localizedLang = lang;
    untrack(() => { localize(data); localize(session.me); });
  });

  // ---- a new achievement level the app hasn't celebrated yet: one moment at a time, once the app has settled ----
  // (and after signing in later: a returning student may bring one)
  let booted = $state(false), wasStudent = false;
  // the launch's Afisha load answered (loadAfisha never rejects); set in onMount below
  let afishaDone!: () => void;
  const afishaIn = new Promise<void>((r) => (afishaDone = r));
  $effect(() => {
    const st = !!session.me?.student;
    if (st !== wasStudent) untrack(() => void loadNews(true));
    if (st && !wasStudent && booted) { moment(tgComment, true); moment(celebrate); } // signed in just now: his comment first
    wasStudent = st;
  });
  // The launch copy draws immediately. Private preloads need the memberships and role from /me.
  const student = $derived(session.boardKnown && session.me?.student && !session.banned && !session.revoked ? session.me.id : null);
  $effect(() => {
    const uid = student;
    if (uid === null) return;
    void afishaIn.then(() => idle(() => {
      if (student !== uid) return;
      loadMine();
      void loadInbox(true);
    }));
  });
  // A role change can revoke posting while the same student still has the Gallery open.
  const galleryViewer = $derived(student !== null && !session.me?.student?.manual ? `${student}:${session.me?.role}` : null);
  let previousGalleryViewer: string | null = null;
  $effect(() => {
    const viewer = galleryViewer;
    if (previousGalleryViewer !== null) data.galleryPost = viewer === null ? null : undefined;
    previousGalleryViewer = viewer;
    if (viewer !== null) void afishaIn.then(() => idle(() => { if (galleryViewer === viewer) void loadGallery(); }));
  });

  function warmNavigation() {
    if (session.banned || session.revoked) return;
    void loginSheet().catch(() => {}); void askSheet().catch(() => {});
    warm(chunks.person); warm(chunks.club); warmMenu();
    warm(chunks.awards); warm(chunks.pay);
    void import('./lib/offlineTickets').catch(() => {}); // ready before the app goes to the background (keep(true))
    if (inTelegram && session.me && !session.me.canDm && !session.me.demo) warm(dmSheet);
    // (the tabs' chunks: prebuild and warmChannel fetch them one per idle moment, not all in the first frame)
  }



  onMount(() => {
    // Drop old navigation checkpoints, including per-copy keys in both sign-in modes.
    try {
      for (let i = localStorage.length - 1; i >= 0; i--) {
        const key = localStorage.key(i);
        if (key && /^(?:kb-nav(?::\d+)?|kb-(?:web-)?recovery:\d+:[^:]*:kb-nav:[^:]*)$/.test(key)) localStorage.removeItem(key);
      }
    } catch { /* storage blocked */ }
    count(launchedFrom(tg.startParam));
    const offBack = backButton.onClick(() => { if (!overlays.some((o) => !o.closing) && backTo.fn) backTo.fn(); else close(); });
    // the last copy first (the instant re-open), the server's answer replaces it
    const snap = session.me?.demo ? null : readCache(inTelegram ? tg.user?.id : session.me?.tg.id);
    if (snap) {
      localize(snap); // translate the plain cache before assigning it to reactive state
      if (inTelegram) {
        session.me = snap.me; session.ready = true; session.board = !!snap.me?.board; session.off = snap.me?.off ?? []; session.channel = !!snap.me?.forumChannel; // the last launch's word until the server's
      }
      data.events = snap.events; data.orgs = snap.orgs; data.schedule = snap.schedule; data.posts = snap.posts; data.castings = snap.castings ?? []; data.friends = snap.friends ?? null; data.myCard = snap.myCard ?? null; data.news = snap.news ?? null; data.studio = snap.studio ?? {}; data.team = snap.team ?? {}; data.eventsReady = true;
      data.scheduleReady = !!snap.schedule.length; data.postsReady = !!snap.posts.length;
      // The photos can draw immediately. Add needs the current posting permission from loadGallery.
      data.gallery = snap.gallery ?? []; data.galleryAlbums = snap.galleryAlbums ?? [];
      setTimeout(() => moment(installHint)); // the last launch's word is enough to decide: at once, not after the server
    }
    const cached = inTelegram && snap ? session.me : undefined; // still this after the load: the server's answer never came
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
      const credits = settled.then(() => { if (!session.banned && !session.revoked) return loadCredits(); });
      if (session.banned || session.revoked) return;
      void settled.then(() => { if (!session.banned && !session.revoked) void loadSupport(); });
      requestAnimationFrame(() => setTimeout(warmNavigation));
      // A Microsoft return without a start parameter can still carry a verified pending claim.
      const microsoftReturn = !!(session.me?.msPending || session.me?.msMove);
      // a game I'm still in: straight back into it (a sheet like a tap's: the launch's moments wait behind it)
      // (not on the last launch's copy: an /api/me that failed or was overtaken; not over a Microsoft return)
      const game = !microsoftReturn && resumeGame(session.me?.game, tg.startParam, session.failed || session.me === cached);
      if (inTelegram && !tg.startParam && session.me && !session.me.student?.ms && !microsoftReturn && areaOn('portal')) {
        void api.msClaim('').then(async () => {
          await loadMe();
          if (session.banned || session.revoked) return;
          haptic.ok();
          if (session.me?.student?.ms) say(t('login.msDone'), 'sparkles_3d');
          msBack(true);
        }, () => {});
      }
      if (!tg.startParam && !microsoftReturn && !gated && !session.tgComment && !overlays.length && !game) {
        // The greeting names the next class or event, so it still waits for the agenda.
        void afisha.then(() => { if (!session.banned && !session.revoked) moment(greet, true); }); // a toast, or the team's own hello: no offer
      }
      if (tg.startParam) deepLink();
      else if (microsoftReturn) msBack();
      void credits.then(() => {
        const v = data.credits?.version, k = `cr.asked.${v}`;
        if (data.credits?.mine?.consent !== null || data.credits?.mine == null || ui.gate) return;
        // marked asked as it shows, not as it queues: one the launch's budget dropped comes next launch
        moment(() => { try { if (localStorage.getItem(k)) return; localStorage.setItem(k, '1'); } catch { return; } sheets.creditAsk(); });
      });
      // the owner: Android people are offered the Google Play closed test on entry (no broadcast), once more 3 days on
      // if they closed it (lib/androidTest.ts); never once they've opened the installed app. Profile's row stays.
      if (onAndroid && inTelegram && !ui.gate && !session.me?.androidApp) {
        // (offerDue marks it offered: asked as it shows, so one the launch's budget dropped comes next launch)
        moment(() => { const due = offerDue(); if (due === 'again') count('andr.again'); if (due) return lazy(() => import('./screens/sheets/AndroidTestSheet.svelte'), {}); });
      }
      setTimeout(chunks.ticket, 1500); setTimeout(warmPages, 3000); setTimeout(warmChannel, 1800); setTimeout(warmSubjects, 3500); setTimeout(prebuild, 2500);
      setTimeout(() => void import('./lib/unstick').then((m) => m.unstick(), () => {}), 1200);
      if (!inTelegram && session.me && !session.me.student?.ms) sheets.login();
      // the launch's own moments, in this order, one at a time once the screen is free; the roster's queue up as it comes.
      // Offers (an award, the home-screen app, ...): one a launch, none on this phone's first (ui.svelte.ts `moment`)
      // DMP at a computer: its registry, wide (once per launch; Back leaves it for the app)
      const desk = deskRegistry(session.me?.oversee, tg.startParam, inTelegram && onComputer);
      // asked again when its turn comes: opened by hand meanwhile (a slow start), it stays as the person left it
      if (inTelegram) {
        moment(tgComment, true);
        if (desk) moment(() => { if (deskRegistry(session.me?.oversee, tg.startParam, inTelegram && onComputer, registryWasOpened())) sheets.registry(); }, true);
      }
      booted = true; setTimeout(() => { moment(celebrate); moment(installHint); moment(dmHint); });
    });
    const clockTimer = setInterval(() => (clock = nowTs()), 30000);

    return () => { offBack(); clearInterval(clockTimer); };
  });
  // a computer: the wheel over the empty sides beside the page's column scrolls the page, as on any web page
  function voidWheel(e: WheelEvent) {
    if (overlays.length || !(e.target as Element).matches?.('html, body, #app, .app, .tab')) return;
    document.querySelector('.tab.on .scroll')?.scrollBy({ top: e.deltaY * (e.deltaMode === 1 ? 16 : 1) });
  }
  // a keyboard's Esc does what Telegram's Back does (Telegram Desktop, a plain browser)
  const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && !gated && overlays.some((o) => !o.closing)) close(); };
</script>

{#snippet banScreen(ban: NonNullable<typeof session.banned>)}
  <div class="banned" role="alertdialog" aria-labelledby="ban-t">
    <span class="bico"><Ban size={34} /></span>
    <h2 id="ban-t" class="t-h2">{t('ban.title')}</h2>
    {#if ban.reason}<p class="t-callout">{t('ban.reason', { reason: ban.reason })}</p>{/if}
    {#if ban.contact}<button class="bapp" onclick={() => openLink('https://t.me/' + ban.contact)}>{t('ban.appeal')}</button>{/if}
    <p class="t-foot">{t('ban.data')}</p>
  </div>
{/snippet}

<svelte:window onkeydown={esc} onwheel={voidWheel} onoffline={() => (data.offline = true)} ononline={online} />
<svelte:document onvisibilitychange={visibility} />

<main class="app">
  {#if session.revoked}
    <div class="banned" role="alert"><p>{t('common.error')}</p></div>
  {:else if !session.banned}
    {#each tabs as tab (tab)}
      <section class="tab" class:home={tab === 'afisha'} class:on={ui.tab === tab} class:after={shell.after} class:out={shell.leaving === tab} class:drawing={shell.drawing === tab && ui.tab !== tab} aria-hidden={ui.tab !== tab} inert={gated}
               onanimationend={(e) => { if (e.target === e.currentTarget && shell.leaving === tab) shell.leaving = null; }}>
        {#if tab === 'afisha'}
          {#if built.afisha}<ListPage />{/if}
        {:else}
          {@const Page = pages[tab]}
          {#if built[tab] && Page}<Page />{/if}
        {/if}
      </section>
    {/each}

    <!-- the feed's posters go full height (the top's fade is the tab's own mask, .tab below) -->
    <div class="botfade" aria-hidden="true" use:unfeed></div>
    <div class="tgfade" aria-hidden="true"></div>
    <div class="cap-theme {capOf?.theme ? `theme-${capOf.theme}` : ''}" class:bare><Capsule {live} title={capTitle} icon={capIcon} spin={!!ui.busy} mark={!ui.busy && !!capOf?.mark} tint={capOf?.tint} /></div>
    <Nav {tabs} labels={tabs.map((k) => TAB_LABEL[k]())} dot={tabs.map((k) => TAB_DOT[k]())} />
    <!-- over a screen that is all its own in a theme of its own (the map's switch), the pills are that theme's, in the same frame -->
    {#if StandaloneBar && ui.pills && !gated}<StandaloneBar back={showBack} tint={capOf?.tint} theme={bareTheme} />{/if}
    {#if Assist && !ui.pills && !gated}<Assist />{/if}

    {#if gated}
      {#await consentGate() then m}<m.default oncancel={() => (asked = false)} />{:catch}{/await}
    {:else}
      <!-- Keep exiting entries mounted until their animation calls removeOverlay. -->
      {#each overlays as o (o.id)}<o.component {...o.props} overlay={o} />{/each}
      {#if booted && session.me?.student && !session.me.student.manual && !session.me.deleteAt}
        {#key session.me.id}
          {#await chessChallenges() then challenge}<challenge.default />{:catch}{/await}
        {/key}
      {/if}
    {/if}
    <Toast />
  {/if}
  {#if session.banned}{@render banScreen(session.banned)}{/if}
  <!-- a phone turned sideways in the home-screen app (iOS can't lock it; Telegram's Mini App is locked by Telegram) -->
  <div class="turn" aria-hidden="true"><Smartphone size={34} /><p class="t-callout">{t('app.turn')}</p></div>
</main>

<style>
  .cap-theme { display: contents; }
  .cap-theme.bare :global(.cap) { visibility: hidden; }
  .turn { display: none; }
  @media (orientation: landscape) and (max-height: 500px) and (pointer: coarse) {
    :global(html[data-web]) .turn { position: absolute; inset: 0; z-index: 10001; display: flex; flex-direction: column; align-items: center;
      justify-content: center; gap: 12px; background: var(--bg); color: var(--text-2); }
  }
  .banned { position: absolute; inset: 0; z-index: 10000; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px;
    padding: 24px; text-align: center; background: var(--glow), var(--bg); }
  .bico { width: 72px; height: 72px; border-radius: 50%; display: grid; place-items: center; background: color-mix(in srgb, var(--danger) 16%, transparent); color: var(--danger-text); }
  .banned p { max-width: 320px; color: var(--text-2); overflow-wrap: anywhere; }
  .bapp { margin-top: 8px; height: 44px; padding: 0 20px; border-radius: var(--r-full); background: var(--surface-2); font: 650 15px/1 var(--font-text); }
  /* and under the bottom bar, softer: the glass still has something to bend (mockup v23) */
  /* Telegram fullscreen only: Telegram draws its own dark scrim behind the clock. Ours is solid under it, then eases out
     over 56 px across Telegram's row, so its edge melts into the page; light enough by the capsules' middle (~20%) that
     their glass takes the content's colour, as the tab bar's does (tokens.css --top-fade-mask). 0 high outside fullscreen
     (--tg-head: 0) */
  .tgfade { position: absolute; top: 0; left: 0; right: 0; height: min(calc(var(--tg-head) * 99), calc(var(--safe-top) + 56px));
    z-index: calc(var(--z-capsule) - 1); pointer-events: none; background: var(--bg);
    -webkit-mask-image: var(--top-fade-mask); mask-image: var(--top-fade-mask); }
  :global(html[data-web]) .tgfade { display: none; }
  :global(html[data-web]) .tab { -webkit-mask-position: 0 0; mask-position: 0 0; } /* the home-screen app's --tg-head is its bar's room */
  .botfade { position: absolute; inset: 0; z-index: calc(var(--z-nav) - 1); pointer-events: none; background: var(--bg);
    -webkit-mask-image: linear-gradient(0deg, rgba(0, 0, 0, 0.85), transparent calc(var(--bottom) + 40px));
    mask-image: linear-gradient(0deg, rgba(0, 0, 0, 0.85), transparent calc(var(--bottom) + 40px)); }
  /* a computer: the page a readable column in the middle, clear of the side rail (ui/Nav) on both sides so it stays
     centred; the Afisha's home wider for its row of cards. The wheel over the empty sides scrolls it (voidWheel) */
  @media (min-width: 800px) {
    :global(html:not([data-ntabs])) .botfade { display: none; }
    :global(html:not([data-ntabs])) .tab { width: min(100% - 224px, 600px); margin-inline: auto; }
    :global(html:not([data-ntabs])) .tab.home { width: min(100% - 224px, 960px); }
  }
  /* clip, not just hidden: a hidden box can still be scrolled by code, and a sheet's scrollIntoView (the club's chats)
     scrolled the whole app 80 px up, the tab bar back into view over the sheet; hidden stays for older webviews */
  .app { position: absolute; inset: 0; overflow: hidden; overflow: clip; background: var(--bg); isolation: isolate; }
  /* Reserve the dock's height, offset and safe area on every scrolling tab, including short pages.
     Legacy tail spacers yield to this padding so the clearance is counted exactly once. */
  .tab > :global(.page.scroll) { padding-bottom: var(--bottom); }
  .tab > :global(.page.scroll > .tail) { display: none; }
  /* one palette on every tab: a hue swap per tab looked childish; the lights wander wide instead of
     breathing in place ("they look sealed, they should float") */
  /* a tab away sits under the one shown (same box), so it never takes a tap: `pointer-events` is inherited, and
     flipping it restyled every node of the tab on each switch (the Forum: 1100 nodes, ~100 ms at 4x CPU) */
  .tab { position: absolute; inset: 0; visibility: hidden; z-index: -1;
    /* the scroll edge: scrolled content fades out under the clock and Telegram's buttons (tokens.css --edge-mask) */
    -webkit-mask-image: var(--edge-mask); mask-image: var(--edge-mask);
    /* Telegram fullscreen: the edge lifted above the capsules (.tgfade does the fade there), so their glass bends the
       content and not a 12% ghost of it; the lift is 0 elsewhere (--tg-head: 0), the taller mask keeps the bottom covered */
    -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat; -webkit-mask-size: 100% calc(100% + 80px); mask-size: 100% calc(100% + 80px);
    -webkit-mask-position: 0 calc(-1 * min(calc(var(--tg-head) * 99), calc(var(--tg-head) / 2 + 29px)));
    mask-position: 0 calc(-1 * min(calc(var(--tg-head) * 99), calc(var(--tg-head) / 2 + 29px))); }
  /* where the engine has it, a tab away is skipped whole (no style, layout or paint while it waits; its scroll and
     layout kept): flipping `visibility` restyled every node of the tab on each switch (5k on a full Afisha: 65 ms) */
  @supports (content-visibility: hidden) { .tab { visibility: visible; content-visibility: hidden; } .tab.drawing { content-visibility: visible; opacity: 0; } }
  /* one page on the screen at a time (owner: two pages showed at once mid-switch): the one left (.out, App's `leaving`)
     fades out fast (--t-fast, --ease-in), then the new tab (.after) fades in on the nav lens's spring in the rest of
     --t-slow, so the switch ends with the lens; with none leaving (the launch) it never waits. The new tab takes taps
     from the first frame. Opacity only, no forwards fill: a lingering transform fill would pin the pages (prototype bug),
     and .out rests at 0 by itself until its class goes */
  .tab.on { visibility: visible; content-visibility: visible; z-index: auto; animation: tabIn var(--t-slow) var(--ease-spring) backwards; }
  .tab.on.after { animation-duration: calc(var(--t-slow) - var(--t-fast)); animation-delay: var(--t-fast); }
  .tab.out { visibility: visible; content-visibility: visible; opacity: 0; animation: tabOut var(--t-fast) var(--ease-in); }
  @keyframes tabIn { from { opacity: 0; } }
  @keyframes tabOut { from { opacity: 1; } }
</style>
