<script lang="ts">
  // App shell: the tabs (one scrolling screen each; what used to be their other pages opens as a sheet), the capsule on
  // top, the nav at the bottom, one overlay stack for sheets. Telegram's Back button closes the top overlay.
  import { onMount, untrack, type Component } from 'svelte';
  import { setLucideProps } from '@lucide/svelte/context';
  import { ui, TABS, overlays, close, say, moment, backTo, goTab, here, type Tab } from './lib/state/ui.svelte';
  import { native, nativeTabs, nativeTickets } from './lib/native';
  import { session, loadMe, runningCheckin } from './lib/state/session.svelte';
  import { CONSENT_VOL } from './lib/legal';
  import { channelUnread, warmChannelFeeds, watchChannelVisit } from './lib/state/channel.svelte';
  import { data, resetResearch, loadResearch, loadResearchRequests, loadGallery, loadNews, loadInbox, eventTeamChunk, skipped, classKey } from './lib/state/data.svelte';
  import { opened } from './lib/greet';
  import { visit } from './lib/helpus';
  import { nameOf } from './lib/short';
  import { sheets } from './lib/state/sheets';
  import { i18n, t, subjectOf } from './lib/i18n/index.svelte';
  import { classEmoji } from './lib/i18n/subjects';
  import { classesLeft } from './lib/classes';
  import { backButton, haptic } from './lib/tg';
  import { api, localize, onFail } from './lib/api';
  import { dayNo, nowTs, time } from './lib/time';
  import LoaderCircle from '@lucide/svelte/icons/loader-circle';
  import Smartphone from '@lucide/svelte/icons/smartphone';
  import Nav from './ui/Nav.svelte';
  import Capsule, { type Live } from './ui/Capsule.svelte';
  import { anthem } from './lib/state/anthem.svelte';
  import { TAB_ICON } from './ui/icons';
  import KbtuMark from './ui/KbtuMark.svelte';
  import Toast from './ui/Toast.svelte';
  import { feedChrome, unfeed } from './ui/chrome';
  import AppTabs from './AppTabs.svelte';
  import { warmMap } from './lib/map';
  // after lib/map: imported before it, the map's place names (i18n/spots) became a chunk of their own at the start
  import { chunks, dropLazy, lazy, openCheckin, warm } from './lib/state/openers';
  import { count, crashed, painted, timed } from './lib/stats';
  import { createAppCache, watchAppResume } from './appCache';
  import { deepLink } from './appLinks';
  import { celebrate, createLaunch, idle, loadMine, prepareLaunch, tgComment } from './appLaunch';
  import { installSheetOpeners } from './appSheets';
  let { standaloneBar: StandaloneBar }: { standaloneBar?: Component<{ back: boolean; tint?: string | null }> } = $props();
  setLucideProps({ size: 22, strokeWidth: 2 }); // stroke 2 everywhere (the design system, Oct 30; was 1.9)

  const channelPage = () => import('./screens/forum/Channel.svelte'); // the forum: posts to the public channel, its own tab (Nov 1)
  // tabs in chunks of their own, out of the start's bundle (the Afisha opens first): Profile, with the lanyards' art (Hero,
  // LanyardBand, ClubScene), was a fifth of the start's code and 41 kB of its CSS; Clubs, the catalogue, ~13 kB gzip more.
  // their chunks are warmed once the first tab is drawn
  const tabPages: Partial<Record<Tab, () => Promise<{ default: Component }>>> = {
    forum: channelPage,
    club: () => import('./screens/afisha/Clubs.svelte'),
    profile: () => import('./screens/profile/Me.svelte'),
  };
  const pages = $state<Partial<Record<Tab, Component>>>({});
  const pageLoads: Partial<Record<Tab, Promise<void>>> = {};
  const pageReady = (k: Tab) => !tabPages[k] || !!pages[k];
  function loadPage(k: Tab): Promise<void> {
    const load = tabPages[k];
    if (!load || pages[k]) return Promise.resolve();
    return (pageLoads[k] ??= load().then((m) => { pages[k] = m.default; }, (e) => { delete pageLoads[k]; throw e; }));
  }
  // the policy changed since this student agreed: nobody is asked on opening the app (owner, Nov 13); the gate comes
  // when they do what the server holds for the policy in force (a post, the assistant: api "forbidden"/"consent" ->
  // sheets.consent), and may be declined. Staff and students added by hand have no consent of theirs; a deletion
  // pending is exempt. Only on the server's word (boardKnown): the launch copy's policy is the default, not the one in force.
  let asked = $state(false);
  // offline, its chunk fails: the gate steps back (the app stays usable) and asks again on the next held action
  const consentGate = () => import('./screens/ConsentGate.svelte').catch((e) => { asked = false; say(t('common.error'), 'warning_3d'); throw e; });
  const gated = $derived.by(() => {
    const s = session.me?.student;
    return !!s && session.boardKnown && !session.me?.deleteAt && asked && !['staff', 'admin', session.policy, session.policy + CONSENT_VOL].includes(s.consent);
  });
  $effect(() => { ui.gate = gated; });
  $effect(() => { if (data.events.some((e) => e.teamMax) || data.past.some((e) => e.teamMax)) void eventTeamChunk().catch(() => {}); });

  // the forum's chunk and its feed with the app, so the tab opens full (the speed rule)
  const warmChannel = () => { if (!session.channel) return; void loadPage('forum').catch(() => {}); warmChannelFeeds(); warm(chunks.research); warm(chunks.researchForm); warm(chunks.researchPropose); };

  const warmNavigation = installSheetOpeners();
  // the iPhone app already open: a tapped notification's "start" arrives as kb:open (ios/, its launch: ?startapp)
  $effect(() => {
    const open = (e: Event) => { const p = (e as CustomEvent<unknown>).detail; if (typeof p === 'string' && p) deepLink(p); };
    addEventListener('kb:open', open);
    return () => removeEventListener('kb:open', open);
  });
  const rosterWelcome = () => import('./screens/sheets/RosterWelcome.svelte'), rosterAsk = () => import('./screens/sheets/RosterAsk.svelte');
  sheets.consent = () => { asked = true; void loadMe(); };
  let registryOpened = false; // in this launch, by any path: the desk's auto-open stays off after it (lib/desk.ts)
  sheets.registry = (focus?: 'memos') => { registryOpened = true; return lazy(() => import('./screens/dmp/RegistrySheet.svelte'), { focus }); };
  sheets.celebrate = () => void celebrate();

  // ---- the Clubs tab: one feed for everyone; a club of mine opens its Studio pushed over it (round 5) ----
  // the bar's tabs: the forum only where the server opened it (FORUM_CHANNEL; its policy section in force)
  const tabs = $derived(TABS.filter((k) => k !== 'forum' || session.channel));
  $effect(() => { if (session.boardKnown && !session.channel && ui.tab === 'forum') ui.tab = 'afisha'; }); // the server's word, not the launch copy's
  $effect(() => {
    const uid = session.me?.id, blocked = session.banned || session.revoked;
    untrack(() => {
      resetResearch();
      if (uid && !blocked) { if (session.channel) void loadResearch(); void loadResearchRequests(); }
    });
  });
  const forumViewer = $derived(!session.banned && !session.revoked && session.boardKnown && session.channel ? session.me?.id : null);
  $effect(() => { if (forumViewer) return watchChannelVisit(); });
  // a role changes a tab's content, never its name
  const TAB_LABEL: Record<Tab, () => string> = { afisha: () => t('tab.afisha'), forum: () => t('tab.forum'), club: () => t('page.clubs'), profile: () => t('tab.profile') };
  const TAB_DOT: Record<Tab, () => boolean> = {
    afisha: () => (session.me?.counters.unreadBroadcasts ?? 0) > 0, forum: () => ui.tab !== 'forum' && channelUnread(), club: () => false,
    profile: () => (session.me?.counters.friendRequests ?? 0) > 0 || (session.me?.counters.inbox ?? 0) > 0,
  };
  // the iPhone app: its own tab bar in place of Nav's tabs, and my tickets kept for the door without a network (native.ts)
  $effect(() => { if (native.has('tabs')) nativeTabs(tabs.map((k) => ({ id: k, title: TAB_LABEL[k](), dot: TAB_DOT[k]() })), ui.tab, gated || !!session.banned || !!session.revoked, goTab); });
  $effect(() => { if (native.has('tickets') && data.eventsReady && !data.error) nativeTickets([...data.events, ...data.opened], i18n.lang); });
  // a screen builds on its first showing and stays alive (scroll kept); a tab never shown builds nothing (the hidden tabs
  // were ~1400 of 1900 nodes and 40 % of the blocking time at start)
  const built = $state<Partial<Record<Tab, boolean>>>({});
  // (the Clubs tab waits for who I am: the copy or the server, a frame; else a member's hidden catalogue built too)
  $effect(() => { if (ui.tab === 'club' && !session.ready) return; if (!built[ui.tab]) built[ui.tab] = true; });
  // a built tab's chunk (offline: tried again on the next switch of tab)
  $effect(() => { void ui.tab; for (const k of TABS) if (built[k] && !pageReady(k)) loadPage(k).catch(() => {}); });
  // ...and once the start has settled, the rest are built one per idle moment, so the first tap on a tab only shows it
  // (a cold mount was the one long task left on a switch: ~1 s at 4x CPU). Away they cost nothing more: the hidden tab
  // is skipped by the engine (AppTabs); their effects wait for ui.tab (loads, the badge's drop, the forum's seen line).
  // A tab built while away was never laid out or drawn: its first showing did all of it inside the tap (Profile: ~150 ms
  // at 4x CPU). So each one, once built, is drawn once in a later idle moment, unseen (.drawing), then skipped again with
  // its layout kept; the tap only shows it.
  let drawing = $state<Tab | null>(null);
  // the tab just left stays drawn under the new one while they crossfade (.tab.out), then is skipped again. Set before
  // the DOM changes (pre), so it never goes hidden in between; one at a time (a third tab cuts the first off).
  // Reduced motion: no fade, it goes at once
  let leaving = $state<Tab | null>(null);
  let lastTab = ui.tab;
  $effect.pre(() => {
    const k = ui.tab;
    if (k === lastTab) return;
    leaving = matchMedia('(prefers-reduced-motion: reduce)').matches ? null : lastTab;
    lastTab = k;
  });
  function prebuild() {
    const k = tabs.find((x) => !built[x] && (x !== 'club' || session.ready));
    if (session.banned) return;
    // the tabs are built: now the map, with MapLibre, its workers and the first floor (owner, Nov 15: the first tap on
    // the map opens it at once, no blank frame)
    if (!k) { idle(warmMap); return; }
    built[k] = true;
    const draw = () => idle(() => {
      if (ui.tab === k) { idle(prebuild); return; }
      drawing = k;
      requestAnimationFrame(() => setTimeout(() => { drawing = null; idle(prebuild); }));
    });
    // a tab in its own chunk is drawn unseen once the chunk is in (else the first tap would lay it out)
    if (pageReady(k)) draw(); else loadPage(k).then(draw, draw);
  }
  // a tab switched to: its time to the screen (the first one is the app's open time, below)
  let firstTab = true;
  $effect(() => {
    const k = ui.tab, at = performance.now();
    count(`tab.${k}`);
    if (firstTab) { firstTab = false; return; }
    untrack(() => loadPage(k)).then(() => timed(`tab.${k}`, at), () => {});
  });
  onFail.fn = (kind) => count(`api.${here()}.${kind}`);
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

  // ---- live capsule: an event today you're going to, or a class within the next hour ----
  let clock = $state(nowTs());
  // the anthem playing in the background (its sheet's small button): the time left, a tap opens the sheet again
  const anthemLive = $derived.by<Live | null>(() => {
    if (!anthem.bg) return null;
    const left = Math.max(0, Math.floor(anthem.dur) - Math.floor(anthem.cur));
    return { kind: 'class', title: t('anthem.title'), at: 0, emoji: 'headphone_3d', tint: 'var(--accent)', label: `−${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`, onopen: () => sheets.anthem() };
  });
  const live = $derived.by<Live | null>(() => {
    const now = clock;
    const running = runningCheckin(now); // wins over a class or an event while it runs
    if (running) return { kind: 'checkin', title: running.title, at: now, emoji: 'laptop_3d', tint: 'var(--accent)', label: t('cap.checkin'), onopen: () => openCheckin(running) };
    if (anthemLive) return anthemLive;
    const today = dayNo(now);
    const ev = data.events.find((e) => e.my?.status === 'going' && e.status !== 'cancelled' && dayNo(e.startsAt) === today && (e.endsAt ?? e.startsAt + 3 * 3600) > now
      && (e.endsAt ?? e.startsAt) - e.startsAt < 86400); // not one of several days (a casting over a week: owner, Nov 3)
    // my club hosts (or co-hosts) it: an hour before till the end, its card with the team's tools (scanner: EventSheet) (owner, Nov 15)
    const mine = new Set(session.me?.memberships.map((x) => x.org.id));
    const host = data.events.find((e) => e.status !== 'cancelled' && (mine.has(e.org.id) || (!!e.coHost && mine.has(e.coHost.id)))
      && e.startsAt - 3600 <= now && (e.endsAt ?? e.startsAt + 3 * 3600) > now && (e.endsAt ?? e.startsAt) - e.startsAt < 86400);
    if (host) {
      const mins = Math.ceil((host.startsAt - now) / 60);
      return { kind: 'event', title: host.title, at: host.startsAt, emoji: host.emoji ?? host.org.emoji, tint: host.tint,
        label: mins > 0 ? t('cap.inMin', { n: mins }) : host.endsAt ? t('cap.until', { time: time(host.endsAt) }) : time(host.startsAt),
        onopen: () => sheets.event(host.id) };
    }
    const cls = classesLeft(data.schedule, now).find((x) => x.b - now <= 3600 && !skipped.has(classKey(today, x.c)));
    if (cls) {
      const mins = Math.ceil((cls.b - now) / 60);
      return { kind: 'class', title: subjectOf(cls.c) + (cls.c.room ? ' · ' + cls.c.room : ''), at: cls.b, emoji: classEmoji(cls.c), tint: '#2FBF71',
        label: mins > 0 ? t('cap.inMin', { n: mins }) : t('cap.until', { time: cls.c.ends }), onopen: () => { ui.tab = 'afisha'; } };
    }
    if (ev) return { kind: 'event', title: ev.title, at: ev.startsAt, emoji: ev.emoji ?? ev.org.emoji, tint: ev.tint, label: time(ev.startsAt), onopen: () => sheets.ticket(ev.id) };
    return null;
  });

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
  const capTitle = $derived(ui.busy || (capOf ? (capOf.mark ? null : capOf.title) : live && (resting || live.kind === 'checkin') ? null : TAB_LABEL[ui.tab]()) || null);
  // a spinner while a tap's work runs; a view that forgot its own icon gets the app's mark (Sparkles is the assistant's alone)
  const capIcon = $derived(ui.busy ? LoaderCircle : capOf ? (capOf.icon ?? KbtuMark) : TAB_ICON[ui.tab]);

  // ---- Back button: closes the top overlay ----
  const showBack = $derived(!session.banned && !session.revoked && ((!gated && overlays.some((o) => !o.closing && !o.holdBack)) || !!backTo.fn));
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
      moment(() => (r.welcome?.length ? lazy(rosterWelcome, { spots: r.welcome }) : lazy(rosterAsk, { row: r.ask![0] })));
    });
  });

  // ---- greeting ----
  opened(nowTs()); // every launch counts for "welcome back", a deep link's too
  idle(() => visit(dayNo(nowTs()))); // and for the one-time help ask (lib/helpus: this phone's days, kept on it), after the first paint
  const cache = createAppCache(() => booted);
  $effect(cache.scheduleSave);
  onMount(() => watchAppResume(cache.saveOnHide, loadMine));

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
  const launch = createLaunch();
  $effect(() => {
    const st = !!session.me?.student;
    if (st !== wasStudent) untrack(() => {
      // known to be a student (the stored copy, the server, a sign-in): Profile's and the club tab's pages fill ahead of a
      // tap. The stories now (StoryRow); the other 10-15 requests wait for the Afisha's answer and an idle moment, so
      // they never compete with the first screen's request
      void loadNews(true);
      void launch.afishaIn.then(() => idle(() => {
        loadMine();
        void loadGallery();
        void loadInbox(true); // staff only (it checks)
      }));
    });
    if (st && !wasStudent && booted) { moment(tgComment); moment(celebrate); } // signed in just now: his comment first
    wasStudent = st;
  });
  onMount(() => {
    prepareLaunch();
    const offBack = backButton.onClick(() => { if (!overlays.some((o) => !o.closing) && backTo.fn) backTo.fn(); else close(); });
    // a keyboard's Esc does what Telegram's Back does (Telegram Desktop, a plain browser)
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && !gated && overlays.some((o) => !o.closing)) close(); };
    addEventListener('keydown', esc);
    launch.start({
      gated: () => gated,
      registryOpened: () => registryOpened,
      prebuild, warmChannel, warmNavigation,
      ready: () => { booted = true; },
    });
    const clockTimer = setInterval(() => (clock = nowTs()), 30000);

    return () => {
      offBack();
      clearInterval(clockTimer);
      removeEventListener('keydown', esc);
    };
  });
</script>

<main class="app">
  {#if !session.revoked && !session.banned}
    <AppTabs {tabs} {built} {pages} {leaving} {drawing} {gated} onleave={() => (leaving = null)} />

    <!-- the feed's posters go full height (the top's fade is the tab's own mask, AppTabs) -->
    <div class="botfade" aria-hidden="true" use:unfeed></div>
    <div class="tgfade" aria-hidden="true"></div>
    <div class="cap-theme {capOf?.theme ? `theme-${capOf.theme}` : ''}" class:bare><Capsule {live} title={capTitle} icon={capIcon} spin={!!ui.busy} mark={!ui.busy && !!capOf?.mark} tint={capOf?.tint} /></div>
    <Nav {tabs} labels={tabs.map((k) => TAB_LABEL[k]())} dot={tabs.map((k) => TAB_DOT[k]())} />
    {#if StandaloneBar && !gated}<StandaloneBar back={showBack} tint={capOf?.tint} />{/if}

    {#if gated}
      {#await consentGate() then m}<m.default oncancel={() => (asked = false)} />{:catch}{/await}
    {:else}
      <!-- Keep exiting entries mounted until their animation calls removeOverlay. -->
      {#each overlays as o (o.id)}<o.component {...o.props} overlay={o} />{/each}
    {/if}
    <Toast />
  {:else}
    <!-- a chunk of its own: only a banned or revoked account sees it, so the start's bundle never carries it -->
    {#await import('./AppAccessStatus.svelte') then m}<m.default />{:catch}{/await}
  {/if}
  <!-- a phone turned sideways in the home-screen app (iOS can't lock it; Telegram's Mini App is locked by Telegram) -->
  <div class="turn" aria-hidden="true"><Smartphone size={34} /><p class="t-callout">{t('app.turn')}</p></div>
</main>

<style>
  .cap-theme { display: contents; }
  .cap-theme.bare :global(.cap) { visibility: hidden; }
  .turn { display: none; }
  @media (orientation: landscape) and (max-height: 500px) {
    :global(html[data-web]) .turn { position: absolute; inset: 0; z-index: 10001; display: flex; flex-direction: column; align-items: center;
      justify-content: center; gap: 12px; background: var(--bg); color: var(--text-2); }
  }
  /* and under the bottom bar, softer: the glass still has something to bend (mockup v23) */
  /* Telegram fullscreen only: Telegram draws its own dark scrim behind its buttons; our page-coloured fade over the page makes
     it read as ours. It ends with Telegram's row (--top: 0 outside fullscreen); the home-screen app has no such scrim (its
     --top is the bar's room, and this ran 60 px past the bar there) */
  .tgfade { position: absolute; top: 0; left: 0; right: 0; height: var(--top); z-index: calc(var(--z-capsule) - 1); pointer-events: none;
    background: linear-gradient(var(--bg), transparent); }
  :global(html[data-web]) .tgfade { display: none; }
  .botfade { position: absolute; inset: 0; z-index: calc(var(--z-nav) - 1); pointer-events: none; background: var(--bg);
    -webkit-mask-image: linear-gradient(0deg, rgba(0, 0, 0, 0.85), transparent calc(var(--bottom) + 40px));
    mask-image: linear-gradient(0deg, rgba(0, 0, 0, 0.85), transparent calc(var(--bottom) + 40px)); }
  /* clip, not just hidden: a hidden box can still be scrolled by code, and a sheet's scrollIntoView (the club's chats)
     scrolled the whole app 80 px up, the tab bar back into view over the sheet; hidden stays for older webviews */
  .app { position: absolute; inset: 0; overflow: hidden; overflow: clip; background: var(--bg); isolation: isolate; }
</style>
