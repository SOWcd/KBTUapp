<script lang="ts">
  import { botUsername } from '../lib/links';
  import { onMount } from 'svelte';
  import LoaderCircle from '@lucide/svelte/icons/loader-circle';
  import SquareArrowUp from '@lucide/svelte/icons/square-arrow-up';
  import LockKeyhole from '@lucide/svelte/icons/lock-keyhole';
  import Send from '@lucide/svelte/icons/send';
  import App, { banScreen } from '../App.svelte';
  import Button from '../ui/Button.svelte';
  import KbtuMark from '../ui/KbtuMark.svelte';
  import StandaloneBar from '../ui/StandaloneBar.svelte';
  import { api, ApiErr } from '../lib/api';
  import { WEB_SESSION_CHANGE } from '../lib/api/client';
  import { unreachable } from '../lib/api/errors';
  import { i18n, t } from '../lib/i18n/index.svelte';
  import { loadMe, session } from '../lib/state/session.svelte';
  import { backButton, inPlayApp, inTelegram, onIos, tg } from '../lib/tg';
  import { entry } from '../lib/stats';
  import { fiveTaps, layoutText } from '../lib/entranceReadout';
  import LayoutReadout from '../ui/LayoutReadout.svelte';
  import { bootOut, bootOver, bootUnder } from '../lib/boot';
  import { APPLE_CONSENT, TG_LINK, appleToken, inApp, native, nonce, pushToken, telegramProof, tgAuthResult } from '../lib/native';
  import { loadWebPush } from '../lib/webpush.svelte';
  import { webPushHint } from '../lib/state/pushHint';
  import { say } from '../lib/state/ui.svelte';
  import { recovery, TICKETS } from '../lib/state/recovery';
  import { BOT_LOGIN, BOT_AGE, BOT_RETRY, GQ_PATH, SI_PATH, dropDoor, gameRequest, gameReturn, keepDoor, rejectedGame, resumeBotGame,
    type SigninAccount, type SigninApp } from '../lib/gpaquestWeb';
  import type { OfflineTicket } from '../lib/offlineTickets';

  // a sign-in request for another site is open here: GPA Quest's first door, or any app's (server logic/oidc.py)
  const gameDoor = GQ_PATH.test(location.pathname);
  const game = gameDoor ? gameRequest(location.search) : null;
  const siDoor = SI_PATH.test(location.pathname);
  const door = !!game || siDoor;
  const resumingGame = resumeBotGame();
  let Consent = $state.raw<typeof import('./SignInWeb.svelte').default>();
  let doorAccount = $state.raw<SigninAccount>();
  let siApp = $state.raw<SigninApp>(); // the site this request is from, as the server checked it
  let embedded = $state(false); // a third party's web view: the page says to open it in a browser
  const GQ_APP = { id: 'gpaquest', name: 'GPA Quest', privacy: 'https://gpaquest.web.app/privacy/', terms: 'https://gpaquest.web.app/pravila/' };
  // back to the site: denied (Cancel, an account that may not sign in) or unavailable, at its verified address alone
  function leave(kind: 'denied' | 'unavailable') {
    if (game) gameReturn(game.state, { error: kind });
    else if (siApp) location.replace(kind === 'denied' ? siApp.deny : siApp.fail);
  }
  async function approveDoor() {
    try {
      if (game) gameReturn(game.state, await api.gqApprove(game, doorAccount!));
      else location.replace((await api.signinApprove(location.search, siApp!, doorAccount!)).redirect);
    } catch { leave('unavailable'); }
  }

  const installed = matchMedia('(display-mode: standalone)').matches || (navigator as Navigator & { standalone?: boolean }).standalone;
  // Do not depend on data-ios-app: a missing launch marker is one of the things this readout diagnoses.
  const canReadLayout = () => onIos && installed && !inTelegram && !inApp && screen.width < 500
    && matchMedia('(max-width: 599.98px)').matches;
  let readout = $state('');
  let emblem: HTMLButtonElement;
  const measure = fiveTaps(() => { if (canReadLayout() && view === 'signin' && !readout) void layoutText().then((text) => (readout = text)); });
  $effect(() => {
    if (!readout || entered || view !== 'signin') return;
    const off = backButton.onClick(() => { readout = ''; emblem?.focus({ preventScroll: true }); });
    backButton.show();
    return () => { off(); backButton.hide(); };
  });
  const inSafari = onIos && !inTelegram && /Safari\//.test(navigator.userAgent) && !/CriOS|FxiOS|EdgiOS|OPiOS|OPT\/|YaBrowser|DuckDuckGo|GSA\//.test(navigator.userAgent); // as public/install.html
  const stays = () => { try { return !!localStorage.getItem('kb-browser'); } catch { return false; } };
  let view = $state<'checking' | 'signin' | 'offline' | 'error' | 'broken'>('checking');
  let entered = $state(false);
  let busy = $state(false), loginFailed = $state(false), stuck = $state(false);
  // The home-screen app keeps its own cookie while Telegram is in front, including across an iOS page reload.
  const START = /^[A-Za-z0-9_-]{1,64}$/; // a start param, as Telegram takes it
  let bot = $state<{ nonce: string; url: string; until: number; start?: string } | null>(resumingGame ? null : keptBot());
  let polling = false, signed = false;
  // The stores' reviewers have no Telegram: a visible username + password (the password is PLAY_DEMO's code)
  let pwOpen = $state(false), pwUser = $state(''), pwPass = $state('');
  async function byPassword(e: SubmitEvent) {
    e.preventDefault();
    if (busy || !pwPass.trim()) return;
    busy = true; loginFailed = false;
    try { await api.webDemo(pwPass.trim()); await enter(); } catch { loginFailed = true; } finally { busy = false; }
  }

  function keptBot() {
    // The return link carries no session: the server still requires this browser's HttpOnly cookie.
    const back = new URLSearchParams(location.hash.slice(1)).get('bot_login');
    if (back !== null) history.replaceState(null, '', location.pathname + location.search);
    let kept: { nonce?: string; until?: number; start?: string } | null = null;
    try { kept = JSON.parse(localStorage.getItem(BOT_LOGIN) ?? 'null'); } catch { /* storage unavailable */ }
    // The link this sign-in began from, only from the same, unexpired browser login attempt; never treated as a redirect URL.
    if (typeof kept?.start === 'string' && START.test(kept.start) && typeof kept.until === 'number' && kept.until + BOT_RETRY > Date.now()
        && (!back || kept.nonce === back)) tg.startParam ||= kept.start;
    if (back && /^[0-9a-f]{32}$/.test(back)) {
      const b = { nonce: back, url: `https://t.me/${botUsername}?start=login_${back}`, until: Date.now() + BOT_AGE };
      try { localStorage.setItem(BOT_LOGIN, JSON.stringify(b)); } catch { /* this page still completes the return */ }
      if (door) keepDoor(back, b.until);
      return b;
    }
    try {
      const b = JSON.parse(localStorage.getItem(BOT_LOGIN) ?? 'null');
      return b && typeof b.nonce === 'string' && /^[0-9a-f]{32}$/.test(b.nonce) && b.until + BOT_RETRY > Date.now() ? b : null;
    } catch { return null; }
  }

  async function byBot() {
    if (busy || polling) return;
    const app = onIos; // straight into the Telegram app: no browser tab left behind
    // Reserve the tab in this tap: browsers block a popup opened after the server answers.
    const tab = app ? null : window.open('about:blank', '_blank');
    if (tab) tab.opener = null;
    busy = true; loginFailed = false;
    try {
      const until = Date.now() + BOT_AGE;
      const { nonce: n, url } = await api.webBotStart();
      signed = false;
      bot = { nonce: n, url, until, ...(START.test(tg.startParam) ? { start: tg.startParam } : {}) };
      try { localStorage.setItem(BOT_LOGIN, JSON.stringify(bot)); } catch { /* no storage: the page still waits */ }
      if (door) keepDoor(n, until);
      if (app) location.href = `tg://resolve?domain=${botUsername}&start=login_${n}`;
      else tab?.location.replace(url); // blocked: the "Open the bot" link below
    } catch { tab?.close(); loginFailed = true; }
    finally { busy = false; }
  }

  // the iPhone app with no Telegram on the phone (the shell says so, WebController.outside): the bot can't open, so
  // Telegram's own page in the system's sign-in sheet signs in instead; closed: nothing happens
  async function telegramSheet() {
    if (entered || view !== 'signin') return; // signed in: some other tg: link failed, never a sign-in over this account
    clearBot();
    if (busy || !native.has('tglink')) return;
    busy = true; loginFailed = false;
    try {
      const state = nonce(), { url } = await api.telegramSignInStart(state);
      const proof = await telegramProof(url, state);
      if (proof) { await api.webLogin(proof); await enter(); }
    } catch { loginFailed = true; }
    finally { busy = false; }
  }

  function clearBot() {
    dropDoor(bot?.nonce);
    bot = null;
    try { localStorage.removeItem(BOT_LOGIN); } catch { /* none kept */ }
  }

  async function recoverBot() {
    // A finish response may be lost after its cookie arrived, even across the attempt's deadline.
    try { await enter(8000); }
    catch (e) { if (e instanceof ApiErr && e.code === 'unauthorized') { clearBot(); loginFailed = true; } }
  }

  async function pollBot() {
    if (!bot || entered || busy || polling || view !== 'signin' || document.visibilityState !== 'visible') return;
    polling = true;
    try {
      if (!signed && bot.until + BOT_RETRY <= Date.now()) { await recoverBot(); return; }
      // The server expires uncollected attempts at two minutes; a lost collection gets one minute to retry.
      signed ||= await api.webBotFinish(bot.nonce);
      if (signed) await enter(8000);
    } catch (e) {
      if (e instanceof ApiErr && e.message === 'web_login') await recoverBot();
      // A dropped connection leaves the attempt waiting; a completed session is found again on reload.
    } finally { polling = false; }
  }

  // limit: the first check gives up after it and shows Retry (a captive portal holds a request for the API's 100 s)
  async function enter(limit = 0) {
    const timed = <T,>(answer: Promise<T>): Promise<T> =>
      limit ? Promise.race([answer, new Promise<never>((_, no) => setTimeout(() => no(new ApiErr('unavailable', 'network')), limit))]) : answer;
    if (door) {
      try {
        const [question, account] = await timed(Promise.all([import('./SignInWeb.svelte'), game ? api.gqBrowser() : api.signinAccount(location.search)]));
        Consent = question.default;
        doorAccount = account;
      } catch (e) {
        if (e instanceof ApiErr && e.code === 'unauthorized' || unreachable(e)) throw e;
        clearBot();
        return leave(!game && e instanceof ApiErr && (e.code === 'not_found' || e.code === 'forbidden') ? 'denied' : 'unavailable');
      }
    } else {
      await loadMe(false, true, await timed(api.me(true)));
      // signed in at /smp: the creator's slides open (main.ts decides before the sign-in); never after the first check
      if (!limit && session.me?.founder && /^\/smp\/?$/.test(location.pathname)) return location.reload();
    }
    entered = true;
    if (seen && !session.me?.demo) entry('entry.collected');
    dropDoor(bot?.nonce);
    try { localStorage.removeItem(BOT_LOGIN); } catch { /* none kept */ }
    if (door) return; // the original tab and query survive the system sign-in sheets and Telegram's return
    void telegramBack();
    void syncPush();
    void loadWebPush().then(webPushHint);
  }

  // the iPhone app: Apple's own prompt once, then this phone's token each launch and return (it can change), for this
  // session only; notifications turned off in iOS Settings take the token off the server
  async function syncPush() {
    if (session.me?.demo) return;
    try {
      const r = await pushToken();
      if (r && 'token' in r) await api.pushDevice(r.token, APPLE_CONSENT);
      else if (r?.denied) await api.dropPushDevice();
    } catch { /* again at the next return to the app */ }
  }

  // back from Telegram's sign-in page (Settings → Link Telegram, logic/apple.py): its proof in #tgAuthResult, linked
  // only when this tab started it (Settings' one-time state, for this account, within 10 minutes): a link carrying
  // someone else's proof links nothing
  async function telegramBack() {
    const m = location.hash.match(/tgAuthResult=([\w+/=-]+)/);
    if (!m) return;
    const state = new URLSearchParams(location.search).get('state');
    history.replaceState(null, '', location.pathname);
    let mine: { state?: unknown; uid?: unknown; at?: unknown } = {};
    try { mine = JSON.parse(sessionStorage.getItem(TG_LINK) ?? '{}'); sessionStorage.removeItem(TG_LINK); } catch { /* no storage: no link */ }
    const age = Date.now() - Number(mine.at);
    if (!state || mine.state !== state || mine.uid !== session.me?.id || !(age >= 0 && age < 600_000)) return;
    try {
      await api.linkTelegram(tgAuthResult(m[1]));
      await loadMe();
      say(t('logins.tgDone'), 'sparkles_3d');
    } catch (e) {
      say(t(e instanceof ApiErr && e.message === 'telegram_taken' ? 'logins.tgTaken' : 'common.error'), 'warning_3d');
    }
  }

  // Sign in with Apple (the iPhone app only, App Store 4.8): Apple's sheet, then our session; closed: nothing happens
  async function apple() {
    if (busy) return;
    busy = true;
    loginFailed = false;
    try {
      const n = nonce(), token = await appleToken(n);
      if (token) { await api.appleLogin({ token, nonce: n, consent: APPLE_CONSENT, lang: i18n.lang }); await enter(); }
    } catch { loginFailed = true; }
    finally { busy = false; }
  }

  let seen = false; // the entrance was on the screen: this sign-in is counted (lib/stats.ts entry), a kept session isn't
  $effect(() => { if (view === 'signin' && !seen) { seen = true; entry('entry.show'); } });

  // while the session is checked the page draws nothing: index.html's boot screen (its emblem) carries on
  async function check() {
    view = 'checking';
    bootOver();
    try { await enter(8000); }
    catch (e) {
      if (session.banned) {
        if (door) leave('unavailable');
        return;
      }
      let next: 'signin' | 'offline' | 'error' = e instanceof ApiErr && e.code === 'unauthorized' ? 'signin' : unreachable(e) ? 'offline' : 'error';
      if (next === 'signin') recovery.drop(TICKETS); // signed out elsewhere: this browser keeps no one's tickets
      // A shared deep link (?startapp=mc) in a plain browser with no session goes to the Telegram mini app (owner Dec 15);
      // the Android app opens kbtu.sow.kz links itself (App Links), so it never reaches this branch from outside
      const start = new URLSearchParams(location.search).get('startapp');
      if (!door && next === 'signin' && start && START.test(start) && !installed && !inApp && !bot) {
        location.replace(`https://t.me/${botUsername}?startapp=${start}`); return;
      }
      // an iPhone's Safari at the bare address: the Home Screen steps first, the sign-in inside the icon (owner Jan 2);
      // "Continue in browser" there comes back as /?browser and is remembered (public/install.html)
      if (next === 'signin' && inSafari && !installed && !inApp && !bot && location.pathname === '/' && !location.search && !location.hash && !stays()) {
        entry('entry.icon');
        location.replace('/install?first'); return;
      }
      kept = [];
      if (door && next !== 'signin') { view = next; return; }
      if (next !== 'signin') {
        const at = signOuts;
        const read = await import('../lib/offlineTickets').then((m) => m.keptTickets, () => undefined);
        const tickets = read?.() ?? []; // the server down is the door without a network too
        // their block's chunk before the page shows: it never lands a moment after the words
        if (tickets.length) Tickets = await import('../ui/OfflineTickets.svelte').then((m) => m.default, () => undefined);
        if (entered || session.banned) return;
        if (at === signOuts && !session.revoked && !recovery.lost()) kept = tickets; else next = 'signin';
      }
      view = next;
      if (view === 'signin') void pollBot();
    }
  }
  // the last signed-in account's own upcoming tickets, for the door without the network (lib/offlineTickets)
  let kept = $state<OfflineTicket[]>([]);
  let Tickets = $state.raw<typeof import('../ui/OfflineTickets.svelte').default>();
  let signOuts = 0;

  onMount(() => {
    if (resumingGame) return;
    if (gameDoor && !game) return rejectedGame(location.search);
    if (!siDoor) void check();
    // the site and its address are checked before anyone signs in: an unknown one is our error page, never a redirect
    else api.signinApp(location.search).then((a) => {
      if ('redirect' in a) return location.replace(a.redirect);
      siApp = a;
      void check();
    }, (e) => {
      embedded = e instanceof ApiErr && e.message === 'embedded';
      view = unreachable(e) ? 'offline' : 'broken';
    });
    // (the first check gave up waiting, then its 401 came: no one's tickets stay on the screen of a browser signed out)
    const ended = () => {
      if (entered) { location.reload(); return; }
      signOuts++;
      recovery.drop(TICKETS);
      if (kept.length) { kept = []; view = 'signin'; }
    };
    const switched = (e: StorageEvent) => { if (e.key === WEB_SESSION_CHANGE) location.reload(); };
    const back = () => {
      void pollBot();
      if (!door && entered && document.visibilityState === 'visible') { void syncPush(); void loadWebPush(); }
    };
    const timer = setInterval(() => void pollBot(), 1500);
    addEventListener('pageshow', back);
    addEventListener('kb:no-telegram', telegramSheet);
    addEventListener('kb:web-session-ended', ended);
    addEventListener('storage', switched);
    document.addEventListener('visibilitychange', back);
    return () => {
      clearInterval(timer);
      removeEventListener('pageshow', back);
      removeEventListener('kb:no-telegram', telegramSheet);
      removeEventListener('kb:web-session-ended', ended);
      removeEventListener('storage', switched);
      document.removeEventListener('visibilitychange', back);
    };
  });

  // the ban's screen is painted under the boot screen: it fades away over it (App does the same for itself)
  $effect(() => { if (session.banned) requestAnimationFrame(() => requestAnimationFrame(bootOut)); });

  // The welcome: the boot screen's emblem lets go of its mark. Ours starts where that one stood, at that one's size,
  // and glides into its tile; the lights wake under the page, the words rise after it.
  const MARK = 44;
  function land(mark: HTMLElement) {
    const from = bootUnder();
    if (!from) return;
    const to = mark.getBoundingClientRect();
    mark.animate([{ transform: `translate(${from.x - to.x}px, ${from.y - to.y}px) scale(${from.width / to.width})` }, { transform: 'none' }],
      { duration: 820, easing: 'cubic-bezier(.32, .72, 0, 1)' });
  }

  // where to come back to from the bot: the app (a store's, or on the home screen), or this browser's tab
  const inApps = installed || inApp || inPlayApp;
  const STEPS = ['web.step1', 'web.botStep2', inApps ? 'web.botStep3' : 'web.botStep3Tab'] as const;

  // stuck: the dock floats over the page (a short window), which then dissolves into the ground under it
  function float(dock: HTMLElement) {
    const page = dock.closest('.entrance')!; // sticky rests on the page's padding edge: a pixel past it means it floats
    const io = new IntersectionObserver(([e]) => { stuck = e.intersectionRatio < 1; },
      { root: page, rootMargin: `0px 0px -${parseFloat(getComputedStyle(page).paddingBottom) + 1}px 0px`, threshold: 1 });
    io.observe(dock);
    return () => io.disconnect();
  }
</script>

{#if entered}
  {#if door && Consent && doorAccount}
    <Consent app={siApp ?? GQ_APP} account={doorAccount} approve={approveDoor} cancel={() => leave('denied')} />
  {:else}
    <App standaloneBar={StandaloneBar} />
  {/if}
{:else if session.banned}
  {@render banScreen(session.banned)}
{:else}
  <main class="entrance scroll" aria-busy={view === 'checking'}>
    {#if view !== 'checking'}
      <div class="col" class:alone={view !== 'signin'}>
        <!-- the tile's glass fades in on its own layer: the mark above it is already gliding in from the boot screen -->
        {#snippet mark()}
          <span class="pane glass in" style:--i={0}></span><span class="mark" {@attach land}><KbtuMark size={MARK} /></span>
        {/snippet}
        {#if view === 'signin' && canReadLayout()}
          <button class="tile" type="button" aria-label={t('web.layoutReadout')} onclick={measure} bind:this={emblem}>{@render mark()}</button>
        {:else}
          <span class="tile">{@render mark()}</span>
        {/if}
        {#if view !== 'signin'}
          <p class="fs-body dim in" style:--i={1}>{t(view === 'offline' ? 'common.offline' : view === 'broken' ? (embedded ? 'si.embedded' : 'si.broken') : 'common.server')}</p>
          {#if view !== 'broken'}<div class="retry in" style:--i={2}><Button kind="primary" onclick={siDoor && !siApp ? () => location.reload() : check}>{t('common.retry')}</Button></div>{/if}
          {#if kept.length && Tickets}<div class="kept in" style:--i={3}><Tickets tickets={kept} /></div>{/if}
        {:else}
          <h1 class="fs-title in" style:--i={1}>{t('web.hello')}</h1>
          <p class="about fs-body dim in" style:--i={2}>{t('web.about')}</p>
          <ol class="steps fs-body">
            {#each STEPS as key, n (key)}<li class="in" style:--i={n + 3}><b class="num fs-cap">{n + 1}</b><span>{t(key)}</span></li>{/each}
          </ol>
          <p class="private fs-sub in" style:--i={7}><LockKeyhole size={16} /><span>{t('web.private')}</span></p>
          <!-- It floats (sticky) at the bottom of a short window, the page passing under it: the way in is always in sight -->
          <div class="enter in" class:stuck style:--i={8} {@attach float}>
            <div class="dock glass glass-pill">
              <button class="apple fs-body" onclick={byBot} disabled={busy}><Send size={18} />{t('logins.telegram')}</button>
              {#if busy}<span class="spinner" role="status" aria-label={t('web.loading')}><LoaderCircle size={20} /></span>{/if}
            </div>
            {#if bot}
              <p class="wait fs-body" role="status">{t(inApps ? 'web.botWaiting' : 'web.botWaitingTab')} <a class="again" href={bot.url} target="_blank" rel="noopener">{t('web.botOpen')}</a></p>
            {/if}
            {#if native.has('apple')}
              <!-- the same dock and size as Telegram's button: neither way in is the lesser one (App Store 4.8) -->
              <div class="dock glass glass-pill">
                <button class="apple sia fs-body" onclick={apple} disabled={busy}>
                  <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M12.152 6.896c-.948 0-2.415-1.078-3.96-1.04-2.04.027-3.91 1.183-4.961 3.014-2.117 3.675-.546 9.103 1.519 12.09 1.013 1.454 2.208 3.09 3.792 3.039 1.52-.065 2.09-.987 3.935-.987 1.831 0 2.35.987 3.96.948 1.637-.026 2.676-1.48 3.676-2.948 1.156-1.688 1.636-3.325 1.662-3.415-.039-.013-3.182-1.221-3.22-4.857-.026-3.04 2.48-4.494 2.597-4.559-1.429-2.09-3.623-2.324-4.39-2.376-2-.156-3.675 1.09-4.61 1.09zM15.53 3.83c.843-1.012 1.4-2.427 1.245-3.83-1.207.052-2.662.805-3.532 1.818-.78.896-1.454 2.338-1.273 3.714 1.338.104 2.715-.688 3.559-1.701"/></svg>
                  {t('logins.apple')}
                </button>
              </div>
              <p class="fs-cap dim">{t('logins.appleNote')}</p>
            {/if}
            {#if loginFailed}<p class="fs-sub" role="alert">{t('web.signInFailed')}</p>{/if}
          </div>
          <p class="fine fs-cap in" style:--i={9}>{t('web.cookie')} <a href="/privacy?lang={i18n.lang}" target="_blank" rel="noopener">{t('web.policy')}</a>{#if inApp} · <a href="/terms?lang={i18n.lang}" target="_blank" rel="noopener">{t('login.terms')}</a>{/if}</p>
          {#if onIos && !installed && !inApp}<a class="fine hint fs-cap in" style:--i={10} href="/install"><SquareArrowUp size={14} /><span>{t('web.install')}</span></a>{/if}
          <!-- the stores' reviewers alone: last on the page, so no student takes it for theirs; its words are in the review notes (ios/README.md, android/README.md) -->
          {#if pwOpen}
            <form class="pw" onsubmit={byPassword}>
              <input class="fs-body" name="username" autocomplete="username" placeholder={t('web.pwUser')} aria-label={t('web.pwUser')} bind:value={pwUser}>
              <input class="fs-body" name="password" type="password" autocomplete="current-password" placeholder={t('web.pwPass')} aria-label={t('web.pwPass')} bind:value={pwPass}>
              <button class="apple fs-body" type="submit" disabled={busy || !pwPass.trim()}>{t('web.pwGo')}</button>
            </form>
          {:else}
            <button class="pwlink fs-cap" type="button" onclick={() => (pwOpen = true)}>{t('web.pwOpen')}</button>
          {/if}
        {/if}
      </div>
    {/if}
  </main>
  {#if readout && view === 'signin'}
    <StandaloneBar back backOnly />
    <div class="readout"><LayoutReadout text={readout} /></div>
  {/if}
{/if}

<style>
  /* No ground of its own: index.html's boot screen lies under it, its lights awake. Apple's welcome sheet: the mark in
     a glass app tile, the words, the steps as one quiet timeline, and the action at the bottom under the thumb with its
     privacy note above it and the fine print below. Glass only on the two floating things: the tile and the dock. */
  .entrance { position: absolute; inset: 0; display: flex; flex-direction: column;
    padding: calc(var(--safe-top) + var(--s-10)) var(--s-6) calc(var(--safe-bottom) + var(--s-6)); text-align: center; }
  /* margin auto, not justify-content: a short window scrolls from the top instead of cutting it. As tall as the
     phone: the action rests at the bottom there; a computer's window doesn't pull the page apart */
  .col { display: flex; flex-direction: column; align-items: center; flex: none; width: 100%; max-width: 336px; min-height: 100%; margin: auto; }
  @media (min-width: 600px) { .col { min-height: min(100%, 720px); } }
  .col.alone { min-height: 0; }
  .tile { position: relative; display: grid; place-items: center; flex: none; width: 84px; height: 84px; margin-bottom: var(--s-6); color: var(--text); }
  .pane { position: absolute; inset: 0; border-radius: var(--r-l); }
  .mark { position: relative; display: flex; transform-origin: 0 0; }
  .readout { position: absolute; z-index: var(--z-sheet); top: var(--page-top); left: var(--s-4); right: var(--s-4); }
  /* the words rise one after another behind the mark, all inside ~1.4 s */
  .in { animation: up 640ms var(--ease-spring) both; animation-delay: calc(200ms + var(--i) * 60ms); }
  @keyframes up { from { opacity: 0; transform: translateY(16px); } }

  .pwlink { min-height: var(--tap); max-width: 36ch; margin-top: var(--s-2); padding: var(--s-1); color: var(--text-3); font-weight: 450; line-height: 1.4; text-wrap: balance; }
  .pw { display: flex; flex-direction: column; align-items: center; gap: var(--s-2); width: min(100%, 22rem); margin-top: var(--s-4); }
  .pw input { width: 100%; padding: var(--s-3) var(--s-4); border-radius: var(--r-full); border: 1px solid var(--line, #8884); background: transparent; color: inherit; }
  .again { color: var(--text-2); text-decoration: underline; text-underline-offset: 3px; }
  .wait { font-weight: 600; }
  .wait .again { white-space: nowrap; }
  .about { max-width: 28ch; margin-top: var(--s-3); text-wrap: balance; }
  .retry { margin-top: var(--s-6); }
  .kept { width: 100%; margin-top: var(--s-8); }

  /* the sign-in as a timeline: a numeral in a small disc, a hairline rail running through them */
  .steps { width: 100%; margin-top: var(--s-8); list-style: none; text-align: start; color: var(--text-2); }
  .steps li { position: relative; display: flex; align-items: flex-start; gap: var(--s-3); padding-bottom: var(--s-5); }
  .steps li:last-child { padding-bottom: 0; }
  .steps li:not(:last-child)::before { content: ''; position: absolute; left: 12.5px; top: 31px; bottom: 5px; width: 1px; background: var(--line-2); }
  .num { display: grid; place-items: center; flex: none; width: 26px; height: 26px; border-radius: var(--r-full); background: var(--fill);
    color: var(--text); font-variant-numeric: tabular-nums; }
  .steps span { padding-top: 3px; }

  .private { margin-top: auto; padding-top: var(--s-8); display: flex; flex-direction: column; align-items: center; gap: var(--s-2); max-width: 34ch; color: var(--text-3); text-wrap: balance; }
  .private :global(svg) { flex: none; color: var(--text-2); }
  .enter { position: sticky; bottom: 0; z-index: 1; display: flex; flex-direction: column; align-items: center; gap: var(--s-3); margin-top: var(--s-5); }
  /* floating: the ground's colour rises behind the dock, the text under it fades out instead of being cut mid-line */
  .enter::before { content: ''; position: absolute; z-index: -1; left: 50%; width: 100vw; margin-left: -50vw; top: calc(-1 * var(--s-10));
    bottom: calc(-1 * (var(--safe-bottom) + var(--s-6))); background: linear-gradient(transparent, var(--bg) var(--s-10));
    opacity: 0; transition: opacity var(--t-base) var(--ease); pointer-events: none; }
  .enter.stuck::before { opacity: 0.9; }
  .enter p { max-width: 30ch; text-wrap: balance; }
  .dock { position: relative; display: grid; place-items: center; padding: var(--s-2); border-radius: var(--r-full); }
  .apple { display: flex; align-items: center; justify-content: center; gap: var(--s-2); width: 238px; max-width: 100%; height: 40px;
    border-radius: var(--r-full); background: var(--text); color: var(--bg); font-weight: 600; }
  .apple:disabled { opacity: 0.35; }
  /* Apple's own look: pure black on a light page, white on a dark one (its guidelines), Telegram's button's size */
  .sia { background: black; color: white; }
  :global(:root[data-theme='dark']) .sia { background: white; color: black; }

  .fine { max-width: 36ch; margin-top: var(--s-4); color: var(--text-3); font-weight: 450; line-height: 1.4; text-wrap: balance; }
  .fine a, a.fine { color: var(--text-2); text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 3px; }
  .hint { display: flex; align-items: center; justify-content: center; min-height: var(--tap); margin-top: var(--s-3); }
  .hint :global(svg) { display: inline; margin-inline-end: var(--s-1); vertical-align: -2px; }

  .spinner { position: absolute; display: flex; color: var(--text); animation: turn 900ms linear infinite; }
  @keyframes turn { to { transform: rotate(1turn); } }
  @media (prefers-reduced-motion: reduce) { .in, .spinner { animation: none; } }
</style>
