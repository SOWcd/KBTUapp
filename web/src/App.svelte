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
  import { ui, TABS, overlays, close, back, inFront, say, moment, backTo, goTab, here } from './lib/state/ui.svelte';
  import { joinAsk, takeJoin } from './lib/state/join.svelte';
  import { openJoinAsk } from './screens/join/said';
  import { native, nativeTabs, nativeTickets } from './lib/native';
  import { session, loadMe, areaOn } from './lib/state/session.svelte';
  import { policySettled, readCache } from './lib/state/cache';
  import { bootOut, bootShow, firstScreen } from './lib/boot';
  import { recovery } from './lib/state/recovery';
  import { warmChannelFeeds, watchChannelVisit } from './lib/state/channel.svelte';
  import { loadSubjects, subjReady } from './lib/state/subjects.svelte';
  import { data, resetResearch, loadResearch, loadResearchRequests, loadAfisha, loadSchedule, eventTeamChunk } from './lib/state/data.svelte';
  import { loadCredits } from './lib/state/lists';
  import { loadSupport, loadInbox } from './lib/state/staffData';
  import { loadGallery } from './lib/state/gallery';
  import { loadSkipped } from './lib/state/skips';
  import { opened } from './lib/greet';
  import { ahead, lean } from './lib/lean';
  import { nameOf } from './lib/short';
  import { sheets } from './lib/state/sheets';
  import { i18n } from './lib/i18n/index.svelte';
  import { backButton, haptic, inTelegram, onComputer, tg } from './lib/tg';
  import { statusScene } from './lib/statusColor';
  import { deskRegistry } from './lib/desk';
  import { api, localize, onFail } from './lib/api';
  import { nowTs } from './lib/time';
  import { weekNow } from './lib/classes';
  import LoaderCircle from '@lucide/svelte/icons/loader-circle';
  import Smartphone from '@lucide/svelte/icons/smartphone';
  import Nav from './ui/Nav.svelte';
  import Capsule from './ui/Capsule.svelte';
  import { TAB_ICON } from './ui/icons';
  import KbtuMark from './ui/KbtuMark.svelte';
  import Toast from './ui/Toast.svelte';
  import Button from './ui/Button.svelte';
  import ConsentGate from './screens/ConsentGate.svelte'; // with the app, not a chunk: it is whole in its first frame, network or not
  import { warmMenu } from './ui/menu';
  import { feedChrome } from './ui/chrome';
  import AppTabs, { TAB_LABEL, TAB_DOT } from './AppTabs.svelte';
  import './lib/map'; // its place in the import order; warmMap is lib/state/tabs.svelte.ts's
  // after lib/map: imported before it, the map's place names (i18n/spots) became a chunk of their own at the start
  import { chunks, dropLazy, lazy, resumeGame, warm } from './lib/state/openers';
  import { chessChallenges, deepLink, msBack, resume } from './lib/state/links';
  import { celebrate, dmHint, dmSheet, greet, installHint, tgComment, webLoginHint } from './lib/state/moments';
  import { liveAt } from './lib/state/live';
  import { keepLaunchCopy, loadMine } from './lib/state/keep.svelte';
  import { idle, tabShell } from './lib/state/tabs.svelte';
  import { askSheet, loginSheet, registryWasOpened, setShellSheets } from './lib/state/shellSheets';
  import { acted, CALLS, count, crashed, launchedFrom, painted } from './lib/stats';
  let { standaloneBar: StandaloneBar }: { standaloneBar?: Component<{ back: boolean; tint?: string | null; theme?: 'light' | 'dark'; inert?: boolean; hidden?: boolean }> } = $props();
  setLucideProps({ size: 22, strokeWidth: 2 }); // stroke 2 everywhere (the design system, Oct 30; was 1.9)

  // sheets reachable from anywhere: their openers are lib/state/openers.ts; the few that need the shell (login, ask,
  // askText, assistant, consent, registry, celebrate, deepLink) are set by lib/state/shellSheets.ts
  const settingsList = () => import('./screens/profile/SettingsList.svelte'); // the settings under my lanyard (Me)
  // Ask a signed-in student on each launch until they accept. Wait for the server's reply before acting on the cached seat.
  // A guest (never signed in, or the account just deleted) has nothing to accept: they agree when they sign in.
  let asked = $state(true);
  const gated = $derived(session.boardKnown && asked && !!session.me?.student && session.me.consentAccepted === false && !session.me.deleteAt);
  // The launch waits under the splash when the phone's copy can't say the gate is not due (cache.ts policySettled; onMount)
  let unsure = $state(false), slow = $state(false);
  const held = $derived(unsure && !session.boardKnown && !session.banned && !session.revoked);
  const waiting = $derived(held && (slow || session.failed)); // no answer: the splash gives way to why
  // The gate is on the screen until its exit has ended. Under it the page and the bars are as they will stand; sheets,
  // moments and Back hold until it is gone.
  let gateUp = $state(false);
  $effect.pre(() => { if (gated) gateUp = true; });
  const covered = $derived(held || gated || gateUp);
  // a webview hidden mid-exit can lose the animation's end (ui.svelte.ts sweep): the app is never held by a gate long gone
  $effect(() => { if (gated || !gateUp) return; const id = setTimeout(() => (gateUp = false), 1500); return () => clearTimeout(id); });
  // the server's word on this account, whichever load brought it (onMount's loop, the network's return)
  let known!: () => void;
  const answered = new Promise<void>((r) => (known = r));
  $effect(() => { if (session.boardKnown || session.banned || session.revoked) known(); });
  $effect(() => { ui.gate = covered; });
  // a club's Studio pane and its Team are chunks: fetch them ahead, so they open in the tap's frame;
  // the Feed, News, Friends and the settings list too (pages once, sheets now), so they open in the tap's frame
  $effect(() => { if (data.events.some((e) => e.teamMax) || data.past.some((e) => e.teamMax)) void eventTeamChunk().catch(() => {}); });
  const warmPages = () => { [chunks.feed, chunks.news, chunks.friends, settingsList, chunks.people, chunks.photos, chunks.album, chunks.gallery].forEach(warm); if (session.me?.bigScreen) warm(chunks.screen); if (session.me?.gpaquest) warm(chunks.gpaQuest); if (!session.me?.memberships.length) return; warm(chunks.studio); warm(chunks.team); };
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
  // live while open (lib/state/wire.ts), its chunk after the first screen; offline just then: tried again
  const liveViewer = $derived(!session.banned && !session.revoked && session.boardKnown && !session.me?.demo ? session.me?.id : null);
  $effect(() => {
    if (!liveViewer) return;
    let stop = () => {}, off = false;
    const go = () => { if (!off) void import('./lib/state/wire').then((m) => { if (!off) stop = m.wire(); }, () => setTimeout(go, 10_000)); };
    void afishaIn.then(() => idle(go));
    return () => { off = true; stop(); };
  });
  const skipAccount = $derived(session.verified && !session.banned && !session.revoked ? session.me?.id : null);
  $effect(() => {
    const account = skipAccount;
    untrack(() => loadSkipped(account ? recovery.scope() : null));
  });
  // the iPhone app: its own tab bar in place of Nav's tabs, and my tickets kept for the door without a network (native.ts)
  $effect(() => { if (native.has('tabs')) nativeTabs(tabs.map((k) => ({ id: k, title: TAB_LABEL[k](), dot: TAB_DOT[k]() })), ui.tab, gated || !!session.banned || !!session.revoked, goTab); });
  $effect(() => { if (!session.me?.demo && native.has('tickets') && data.eventsLive && !data.error) nativeTickets(session.me?.deleteAt ? [] : [...data.events, ...data.opened], i18n.lang); });
  // which tabs are built and drawn, their pages' chunks, the one left in the crossfade (lib/state/tabs.svelte.ts)
  const shell = tabShell(() => tabs);
  const { built, pageReady, loadPage, prebuild } = shell;
  onFail.fn = (kind, route) => { count(`api.${here()}.${kind}`); if (kind !== 'consent' && kind !== 'expired' && CALLS.has(route)) count(`call.${route}.${kind}`); };
  addEventListener('error', (e) => crashed(here(), e.error ?? e.message));
  addEventListener('unhandledrejection', (e) => crashed(here(), e.reason));
  // the app's open time ends at the first frame drawn with the first tab built and something to show (the copy or the server)
  let measured = false;
  $effect(() => { if (measured || held || !built[ui.tab] || !pageReady(ui.tab) || !session.ready || !data.eventsReady) return; measured = true; requestAnimationFrame(() => setTimeout(painted)); });
  // the capsule says what the top overlay is; a closing one lets go at once, so it morphs back with the exit.
  // It takes that overlay's own theme too (the map's switch), so it never sits light on a dark map.
  // The top overlay that speaks decides (a Pane at rest is quiet but still the top: the capsule never names the page
  // under it); a menu or an Ask says nothing and lets the one below speak.
  const capOf = $derived([...overlays].reverse().find((o) => inFront(o) && (o.title || o.quiet)));
  // over the Feed the capsule turns into tinted dark glass (chrome.ts); a titled overlay over it (the map, a sheet) takes
  // the normal chrome (owner's video, Oct 25: the map's capsule kept the Feed's tint)
  $effect(() => { feedChrome(capOf?.feed ? 1 : 0, 'opacity 220ms ease'); });
  // a full-screen overlay on top (the map): no capsule of ours over it (owner, Nov 26); it lets go at once on closing
  const frontOverlay = $derived([...overlays].reverse().find(inFront));
  const bare = $derived(!!frontOverlay?.bare);
  // the capsule's and the side pills' look: the surface they sit on, the titled or bare screen in front (a story's dark, the
  // map's); a card sheet stops under them, so the screen under it keeps them (News over GPA Quest: still its navy)
  const looks = $derived([...overlays].reverse().find((o) => inFront(o) && (o.title || o.quiet || o.bare) && (!o.card || o.theme)));
  const barTheme = $derived(looks?.theme);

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
  const capTitle = $derived(ui.busy || (capOf ? capOf.title : live && (resting || onComputer || live.kind === 'checkin') ? null : TAB_LABEL[ui.tab]()) || null);
  // a spinner while a tap's work runs; a view that forgot its own icon gets the app's mark (Sparkles is the assistant's alone)
  const capIcon = $derived(ui.busy ? LoaderCircle : capOf ? (capOf.icon ?? KbtuMark) : TAB_ICON[ui.tab]);

  // ---- Back button: closes the top overlay ----
  const backs = $derived(session.banned || session.revoked ? 0 : (covered ? 0 : overlays.filter((o) => !o.closing).length) + (backTo.fn ? 1 : 0)); // how many it closes, one by one
  $effect(() => { if (backs) backButton.show(backs); else backButton.hide(); });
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
    if (!booted || !r || covered) return;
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

  const { visibility, online } = keepLaunchCopy(() => booted);
  let ratingOwner = $state<string | null>(null);
  $effect(() => {
    if (session.verified && ratingOwner && recovery.scope() !== ratingOwner) data.cachedRatings = [];
  });

  // The API and cache already translate the first load. Walk the reactive stores only when the language changes.
  let localizedLang = untrack(() => i18n.lang);
  $effect(() => {
    const lang = i18n.lang;
    if (lang === localizedLang) return;
    localizedLang = lang;
    untrack(() => { localize(data); localize(session.me); });
  });

  // ---- an ask to come into the app's Telegram channel or group (lib/state/join.svelte.ts; nothing while the server's
  // switch is off). Look B, a sheet: one of the launch's moments, queued when the first thing is opened, so it comes
  // once that is closed and never at the entry; look A is a card in the Afisha's and the Forum's own flow ----
  $effect(() => takeJoin(session.me?.join));
  let joinQueued = false;
  $effect(() => {
    if (joinQueued || joinAsk.look !== 'b' || !joinAsk.ask || !overlays.length) return;
    joinQueued = true;
    moment(() => (joinAsk.ask ? openJoinAsk(joinAsk.ask) : undefined));
  });

  // ---- a new achievement level the app hasn't celebrated yet: one moment at a time, once the app has settled ----
  // (and after signing in later: a returning student may bring one)
  let booted = $state(false), wasStudent = false;
  // The launch's Afisha load answered (loadAfisha never rejects); set in onMount below.
  let afishaDone!: () => void;
  const afishaIn = new Promise<void>((r) => (afishaDone = r));
  $effect(() => {
    const st = !!session.me?.student;
    if ((!session.boardKnown || !session.me?.memberships.length) && data.news?.casts.length) data.news = { ...data.news, casts: [] };
    if (!st && wasStudent) data.news = null; // loadMine reads the new student's news
    if (st && !wasStudent && booted) untrack(() => { data.scheduleReady = false; void loadSchedule(); }); // a guest's empty timetable is not mine
    if (st && !wasStudent && booted) { moment(tgComment, true); moment(celebrate); } // signed in just now: his comment first
    wasStudent = st;
  });
  // Private preloads need fresh /me and the first screen, never its unrelated timetable or past-list requests.
  const student = $derived(session.boardKnown && session.me?.student && !session.banned && !session.revoked ? session.me.id : null);
  let mineFor: number | null = null, mineAt = 0;
  $effect(() => {
    const uid = student;
    if (uid === null) { mineFor = null; mineAt = 0; return; }
    if (mineFor === uid) return;
    mineAt ||= Date.now();
    let cancelled = false;
    const load = () => {
      if (cancelled || student !== uid || mineFor === uid) return;
      mineFor = uid;
      loadMine();
      void loadInbox(true);
    };
    if (data.eventsReady) idle(load);
    const timer = setTimeout(load, Math.max(0, mineAt + 5000 - Date.now()));
    return () => { cancelled = true; clearTimeout(timer); };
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
    const offBack = backButton.onClick((slid) => { if (!overlays.some((o) => !o.closing) && backTo.fn) backTo.fn(); else back(slid === true); });
    // the last copy first (the instant re-open), the server's answer replaces it
    const snap = session.me?.demo ? null : readCache(inTelegram ? tg.user?.id : session.me?.tg.id);
    if (snap) {
      copy = true;
      localize(snap); // translate the plain cache before assigning it to reactive state
      if (snap.news && (!session.boardKnown || !session.me?.memberships.length)) snap.news.casts = [];
      if (inTelegram) {
        session.me = snap.me; session.ready = true; session.board = !!snap.me?.board; session.off = snap.me?.off ?? []; session.channel = !!snap.me?.forumChannel; // the last launch's word until the server's
      }
      data.events = snap.events; data.orgs = snap.orgs; data.schedule = weekNow(snap.schedule, nowTs()); data.posts = snap.posts; data.castings = snap.castings ?? []; data.friends = snap.friends ?? null; data.myCard = snap.myCard ?? null; data.news = snap.news ?? null; data.studio = snap.studio ?? {}; data.team = snap.team ?? {}; data.eventsReady = true;
      data.scheduleReady = snap.scheduleReady ?? !!data.schedule.length; data.postsReady = !!snap.posts.length;
      data.cachedRatings = snap.ratings ?? [];
      ratingOwner = recovery.scope() ?? recovery.peek(tg.user?.id);
      // The photos can draw immediately. Add needs the current posting permission from loadGallery.
      data.gallery = snap.gallery ?? []; data.galleryAlbums = snap.galleryAlbums ?? [];
      setTimeout(() => moment(installHint)); // the last launch's word is enough to decide: at once, not after the server
    }
    if (inTelegram && !(snap && policySettled(snap))) { unsure = true; bootShow(); setTimeout(() => (slow = true), 8000); }
    const cached = inTelegram && snap ? session.me : undefined; // still this after the load: the server's answer never came
    // a failed check asks again until it is answered: a held launch waits for it, one on its copy goes on meanwhile
    const again = async () => {
      for (let ms = 2000; !session.boardKnown && !session.banned && !session.revoked; ms = Math.min(ms * 2, 30_000)) {
        await new Promise((r) => setTimeout(r, ms));
        await loadMe(true, true);
      }
    };
    const account = inTelegram ? loadMe(false, true).then(() => { void again(); if (unsure) return answered; }) : Promise.resolve();
    const afisha = loadAfisha(inTelegram ? account : undefined);
    void afisha.then(afishaDone);
    // The event sheet warmed once the lists are in, in an idle moment: asked with them, its ~60 files (~60 KB) and their
    // eager compile (vite.config compileHints) held the first screen back on a slow phone and network (e2e/android.spec.ts)
    void afisha.catch(() => {}).then(() => idle(() => warm(chunks.event)));
    void account.then(() => setTimeout(() => (unsure = false))); // past the frame that drew the answer: a gate asked later rises
    void account.then(() => {
      // Made together: its screen, ahead of any tap. Something of mine there and never answered:
      // the "show your name?" sheet once on this phone (owner, Nov 20: few open that screen, so ask at the door)
      // (after the Afisha's answer, in an idle moment: never beside the first screen's request)
      const settled = afishaIn.then(() => new Promise<void>((r) => idle(r)));
      const credits = settled.then(() => { if (!session.banned && !session.revoked) return loadCredits(); });
      if (session.banned || session.revoked) return;
      void settled.then(() => { if (!session.banned && !session.revoked) void loadSupport(); });
      if (lean()) ahead(warmNavigation, 0); else requestAnimationFrame(() => setTimeout(warmNavigation));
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
      if (tg.startParam) {
        deepLink();
        const url = new URL(location.href);
        if (!inTelegram && url.searchParams.has('startapp')) { url.searchParams.delete('startapp'); history.replaceState(history.state, '', url); } // once: a reload, or the next account here, must not run it again
      }
      else if (microsoftReturn) msBack();
      else if (session.me?.student) resume(); // confirmed while this page was gone (in Telegram, on another launch)
      if (session.boardKnown && session.me && !session.me.student && !session.me.demo) acted.guest = () => {
        if (session.me?.student) return;
        try { if (localStorage.getItem('kb-guest')) return; localStorage.setItem('kb-guest', '1'); } catch { return; } // once on this device
        count('guest.useful');
      };
      void credits.then(() => {
        const v = data.credits?.version, k = `cr.asked.${v}`;
        if (data.credits?.mine?.consent !== null || data.credits?.mine == null || ui.gate) return;
        // marked asked as it shows, not as it queues: one the launch's budget dropped comes next launch
        moment(() => { try { if (localStorage.getItem(k)) return; localStorage.setItem(k, '1'); } catch { return; } sheets.creditAsk(); });
      });
      ahead(chunks.ticket, 1500); ahead(warmPages, 3000); ahead(warmChannel, 1800); ahead(warmSubjects, 3500); ahead(prebuild, 2500);
      setTimeout(() => void import('./lib/unstick').then((m) => m.unstick(), () => {}), 1200);
      webLoginHint();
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
  // The boot screen goes once what it leads to is drawn: the app, the policy gate over it, or why it waits
  // (after onMount above: that decides `unsure`)
  // and that is whole: over the last copy at once, else when the launch's own lists are in (lib/boot firstScreen: with a
  // limit), so no block comes in after the splash has gone
  let led = false, copy = false;
  $effect(() => {
    if (led || (held && !waiting)) return;
    led = true;
    void firstScreen(copy ? undefined : afishaIn).then(() => { ui.up = true; bootOut(); });
  });
  // a computer: the wheel over the empty sides beside the page's column scrolls the page, as on any web page
  function voidWheel(e: WheelEvent) {
    if (overlays.length || !(e.target as Element).matches?.('html, body, #app, .app, .tab')) return;
    document.querySelector('.tab.on .scroll')?.scrollBy({ top: e.deltaY * (e.deltaMode === 1 ? 16 : 1) });
  }
  // a keyboard's Esc does what Telegram's Back does (Telegram Desktop, a plain browser)
  const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && !covered && overlays.some((o) => !o.closing)) back(); };
</script>

<!-- the door without a network or with an expired sign-in: my kept tickets (a sign-out or another account has none) -->
{#snippet keptAtDoor()}
  {#await Promise.all([import('./lib/offlineTickets'), import('./ui/OfflineTickets.svelte')]) then [kept, m]}
    {@const tickets = kept.keptTickets(tg.user?.id)}
    {#if tickets.length}<m.default {tickets} />{/if}
  {:catch}{/await}
{/snippet}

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

<main class="app" use:statusScene>
  {#if session.revoked}
    <div class="banned waiting" role="alert">
      <p>{t('common.expired')}</p>
      <Button kind="primary" onclick={() => location.reload()}>{t('common.retry')}</Button>
      {@render keptAtDoor()}
    </div>
  {:else if !session.banned}
    <AppTabs {tabs} {shell} gated={held || gated} />
    <div class="cap-theme {looks?.theme ? `theme-${looks.theme}` : ''}" class:bare><Capsule {live} title={capTitle} icon={capIcon} spin={!!ui.busy} tint={looks?.tint} /></div>
    <Nav {tabs} labels={tabs.map((k) => TAB_LABEL[k]())} dot={tabs.map((k) => TAB_DOT[k]())} />
    <!-- over a screen in a theme of its own (the map's switch, a story), the pills are that theme's, in the same frame -->
    {#if StandaloneBar && ui.pills}<StandaloneBar back={backs > 0} tint={looks?.tint} theme={barTheme} inert={covered || !!frontOverlay?.ownBack} hidden={!!frontOverlay?.ownBack} />{/if}

    {#if gated}<ConsentGate still={unsure || !!document.documentElement.dataset.boot} oncancel={() => (asked = false)} ongone={() => (gateUp = false)} />{/if}
    {#if waiting}
      <div class="banned waiting" role="alert">
        <p>{t(data.offline ? 'common.offline' : 'common.server')}</p>
        {@render keptAtDoor()}
      </div>
    {/if}
    {#if !covered}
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
  .waiting { overflow-y: auto; justify-content: safe center; }
  .bico { width: 72px; height: 72px; border-radius: 50%; display: grid; place-items: center; background: color-mix(in srgb, var(--danger) 16%, transparent); color: var(--danger-text); }
  .banned p { max-width: 320px; color: var(--text-2); overflow-wrap: anywhere; }
  .bapp { margin-top: 8px; height: 44px; padding: 0 20px; border-radius: var(--r-full); background: var(--surface-2); font: 650 15px/1 var(--font-text); }
  /* clip, not just hidden: a hidden box can still be scrolled by code, and a sheet's scrollIntoView (the club's chats)
     scrolled the whole app 80 px up, the tab bar back into view over the sheet; hidden stays for older webviews */
  .app { --app-bottom-fade-ink: rgba(0, 0, 0, 0.16); /* the page under the tab bar: enough of it left for the glass to show */ position: absolute; inset: 0; overflow: hidden; overflow: clip; background: var(--bg); isolation: isolate; }
</style>
