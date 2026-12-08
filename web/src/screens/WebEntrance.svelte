<script lang="ts" module>
  declare global {
    interface Window { kbTelegramLogin?: (user: unknown) => void }
  }
</script>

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
  import { onComputer, onIos } from '../lib/tg';
  import { bootOut, bootOver, bootUnder } from '../lib/boot';
  import { APPLE_CONSENT, TG_LINK, appleToken, inApp, native, nonce, pushToken, telegramProof, tgAuthResult } from '../lib/native';
  import { loadWebPush, setWebPush, webPush } from '../lib/webpush.svelte';
  import { open, say } from '../lib/state/ui.svelte';
  import { askSheet } from '../lib/state/shellSheets';
  import { dropTickets, keptTickets, type OfflineTicket } from '../lib/offlineTickets';

  const installed = matchMedia('(display-mode: standalone)').matches || (navigator as Navigator & { standalone?: boolean }).standalone;
  let view = $state<'checking' | 'signin' | 'offline' | 'error'>('checking');
  let entered = $state(false);
  let busy = $state(false), loginFailed = $state(false), widgetFailed = $state(false), ready = $state(false), stuck = $state(false);
  let retry = $state(0);
  let botLogin = $state<{ nonce: string; url: string; until: number } | null>(null);
  let botPoll: Promise<boolean> | undefined;
  let botExpired = $state(false);

  async function stopBot() {
    botLogin = null;
    // Let a response already setting a cookie finish before another sign-in can set its own.
    return await botPoll?.catch(() => false);
  }

  async function byBot() {
    if (busy) return;
    if (botLogin && Date.now() < botLogin.until) { window.open(botLogin.url, '_blank', 'noopener,noreferrer'); return; }
    const previousPoll = stopBot();
    // Reserve the tab in this tap: browsers block a popup opened after the server answers.
    const tab = window.open('about:blank', '_blank');
    if (!tab) { loginFailed = true; return; }
    tab.opener = null;
    busy = true; loginFailed = false; botExpired = false;
    try {
      if (await previousPoll) { tab.close(); await enter(); return; }
      const until = Date.now() + 300_000; // server/kbtu/logic/web_auth.py: BOT_AGE (seconds)
      const attempt = await api.webBotStart();
      botLogin = { ...attempt, until };
      tab.location.replace(attempt.url);
    } catch { tab.close(); loginFailed = true; }
    finally { busy = false; }
  }

  $effect(() => {
    const attempt = botLogin;
    if (!attempt || entered) return;
    let stopped = false, timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      if (stopped || botLogin !== attempt || botPoll) return;
      clearTimeout(timer);
      if (!busy && Date.now() < attempt.until) {
        try {
          botPoll = api.webBotStatus(attempt.nonce);
          const confirmed = await botPoll;
          if (stopped || botLogin !== attempt) return;
          if (confirmed) {
            botLogin = null; busy = true;
            try { await enter(); } catch { loginFailed = true; }
            finally { busy = false; }
            return;
          }
        } catch (e) {
          if (stopped || botLogin !== attempt) return;
          if (!(e instanceof ApiErr && e.code === 'unavailable')) {
            botLogin = null;
            if (e instanceof ApiErr && e.message === 'web_login') botExpired = true;
            else loginFailed = true;
            return;
          }
        } finally { botPoll = undefined; }
      }
      if (Date.now() >= attempt.until) { botLogin = null; botExpired = true; return; }
      timer = setTimeout(poll, 2000);
    };
    const resume = () => { if (document.visibilityState === 'visible') void poll(); };
    timer = setTimeout(poll, 2000);
    document.addEventListener('visibilitychange', resume);
    window.addEventListener('focus', resume);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', resume);
      window.removeEventListener('focus', resume);
    };
  });

  // limit: the first check gives up after it and shows Retry (a captive portal holds a request for the API's 100 s)
  async function enter(limit = 0) {
    const me = api.me(true);
    await loadMe(false, true, await (limit ? Promise.race([me, new Promise<never>((_, no) => setTimeout(() => no(new ApiErr('unavailable', 'network')), limit))]) : me));
    // signed in at /smp: the creator's slides open (main.ts decides before the sign-in); never after the first check, which main.ts has just refused
    if (!limit && session.me?.founder && /^\/smp\/?$/.test(location.pathname)) return location.reload();
    entered = true;
    void telegramBack();
    void syncPush();
    void loadWebPush().then(offerPush);
  }

  // The home-screen app offers its notifications once per device, on entry: the Settings switch alone went unfound
  // (owner, Dec 8: everything still came through the bot). Yes is the same tap as the switch: consent, then the prompt.
  const OFFERED = 'kb-push-offered';
  async function offerPush() {
    if (!webPush.key || webPush.on || Notification.permission === 'denied' || localStorage.getItem(OFFERED)) return;
    localStorage.setItem(OFFERED, '1');
    const Ask = await askSheet().catch(() => null);
    // done runs inside the tap: iOS asks for permission only from a user gesture, so no await before setWebPush
    if (Ask) open(Ask, { title: t('set.pushOffer'), text: t('set.pushConsent'), ok: t('set.pushOn'), cancel: t('set.pushLater'),
      done: (yes: boolean) => {
        if (yes) setWebPush(true).then((on) => {
          if (on) void loadMe(true);
          else if (Notification.permission === 'denied') say(t('set.pushDenied'), 'warning_3d');
        }, () => say(t('common.error'), 'warning_3d'));
      } });
  }

  // the iPhone app: Apple's own prompt once, then this phone's token each launch and return (it can change), for this
  // session only; notifications turned off in iOS Settings take the token off the server
  async function syncPush() {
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
      await stopBot();
      const n = nonce(), token = await appleToken(n);
      if (token) { await api.appleLogin({ token, nonce: n, consent: APPLE_CONSENT, lang: i18n.lang }); await enter(); }
    } catch { loginFailed = true; }
    finally { busy = false; }
  }

  // while the session is checked the page draws nothing: index.html's boot screen (its emblem) carries on
  async function check() {
    view = 'checking';
    bootOver();
    try { await enter(8000); }
    catch (e) {
      if (session.banned) return;
      view = e instanceof ApiErr && e.code === 'unauthorized' ? 'signin' : unreachable(e) ? 'offline' : 'error';
      if (view === 'signin') dropTickets(); // signed out elsewhere: this browser keeps no one's tickets
      kept = view === 'offline' ? keptTickets() : [];
    }
  }
  // the last signed-in account's own upcoming tickets, for the door without the network (lib/offlineTickets)
  let kept = $state<OfflineTicket[]>([]);

  // the iPhone app: Telegram's page in the system's sign-in sheet (its popup inside the web view loses window.opener on
  // iOS 17.5+), its proof checked against this tap's state (native.ts telegramProof); closed: nothing happens
  async function telegramSheet() {
    if (busy) return;
    loginFailed = false;
    try {
      const state = nonce(), { url } = await api.telegramSignInStart(state);
      const proof = await telegramProof(url, state);
      if (proof) await login(proof);
    } catch { loginFailed = true; }
  }

  // the stores' reviewers have no Telegram: a code from the review notes opens the demo account (android/README.md).
  // In plain sight, never hidden (App Review 2.5.19); for everyone else a wrong code just says so
  let coding = $state(false), code = $state(''), codeFailed = $state(false);
  async function byCode(e: SubmitEvent) {
    e.preventDefault();
    if (busy || !code.trim()) return;
    busy = true;
    codeFailed = false;
    try { await stopBot(); await api.webDemo(code.trim()); await enter(); }
    catch { codeFailed = true; }
    finally { busy = false; }
  }

  async function login(user: unknown) {
    if (busy) return;
    busy = true;
    loginFailed = false;
    try { await stopBot(); await api.webLogin(user); await enter(); }
    catch { loginFailed = true; }
    finally { busy = false; }
  }

  onMount(() => {
    void check();
    const ended = () => { if (entered) location.reload(); };
    const switched = (e: StorageEvent) => { if (e.key === WEB_SESSION_CHANGE) location.reload(); };
    const back = () => { if (entered && document.visibilityState === 'visible') { void syncPush(); void loadWebPush(); } };
    addEventListener('kb:web-session-ended', ended);
    addEventListener('storage', switched);
    document.addEventListener('visibilitychange', back);
    return () => {
      removeEventListener('kb:web-session-ended', ended);
      removeEventListener('storage', switched);
      document.removeEventListener('visibilitychange', back);
    };
  });

  // the app is up and painted under the boot screen: it fades away over it
  $effect(() => { if (entered || session.banned) requestAnimationFrame(() => requestAnimationFrame(bootOut)); });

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

  // the sign-in, start to end: people are wary of typing a phone number into a window
  const STEPS = ['web.step1', 'web.step2', 'web.step3', 'web.step4'] as const;

  // stuck: the dock floats over the page (a short window), which then dissolves into the ground under it
  function float(dock: HTMLElement) {
    const page = dock.closest('.entrance')!; // sticky rests on the page's padding edge: a pixel past it means it floats
    const io = new IntersectionObserver(([e]) => { stuck = e.intersectionRatio < 1; },
      { root: page, rootMargin: `0px 0px -${parseFloat(getComputedStyle(page).paddingBottom) + 1}px 0px`, threshold: 1 });
    io.observe(dock);
    return () => io.disconnect();
  }

  function attachWidget(widget: HTMLElement) {
    const script = document.createElement('script');
    script.src = 'https://telegram.org/js/telegram-widget.js?22';
    script.async = true;
    script.dataset.telegramLogin = botUsername;
    script.dataset.size = 'large';
    script.dataset.onauth = 'kbTelegramLogin(user)';
    script.dataset.requestAccess = 'write';
    script.dataset.lang = i18n.lang === 'en' ? 'en' : 'ru'; // the widget has no Kazakh: Russian reads closer than English
    script.onerror = () => { widgetFailed = true; };
    // Telegram's script puts its iframe in at once, empty and see-through: the slot's pill stays until the button is in it
    ready = false;
    script.onload = () => {
      const frame = widget.querySelector('iframe');
      if (frame) frame.addEventListener('load', () => { ready = true; }, { once: true });
      else ready = true;
    };
    // no button after 15 s (a held connection): the Retry, never an empty place
    const late = setTimeout(() => { if (!ready) widgetFailed = true; }, 15000);
    window.kbTelegramLogin = (user) => void login(user);
    widget.append(script);
    return () => { clearTimeout(late); delete window.kbTelegramLogin; script.remove(); };
  }
</script>

{#if entered}
  <App standaloneBar={StandaloneBar} />
{:else if session.banned}
  {@render banScreen(session.banned)}
{:else}
  <main class="entrance scroll" aria-busy={view === 'checking'}>
    {#if view !== 'checking'}
      <div class="col" class:alone={view !== 'signin'}>
        <!-- the tile's glass fades in on its own layer: the mark above it is already gliding in from the boot screen -->
        <span class="tile"><span class="pane glass in" style:--i={0}></span><span class="mark" {@attach land}><KbtuMark size={MARK} /></span></span>
        {#if view !== 'signin'}
          <p class="fs-body dim in" style:--i={1}>{t(view === 'offline' ? 'common.offline' : 'common.error')}</p>
          <div class="retry in" style:--i={2}><Button kind="primary" onclick={check}>{t('common.retry')}</Button></div>
          {#if kept.length}{#await import('../ui/OfflineTickets.svelte') then m}<div class="kept in" style:--i={3}><m.default tickets={kept} /></div>{/await}{/if}
        {:else}
          <h1 class="fs-title in" style:--i={1}>{t('web.hello')}</h1>
          <p class="about fs-body dim in" style:--i={2}>{t('web.about')}</p>
          <ol class="steps fs-body">
            {#each STEPS as key, n (key)}<li class="in" style:--i={n + 3}><b class="num fs-cap">{n + 1}</b><span>{t(key)}</span></li>{/each}
          </ol>
          <p class="private fs-sub in" style:--i={7}><LockKeyhole size={16} /><span>{t('web.private')}</span></p>
          <!-- Telegram's button is an iframe we can't restyle: it sits in a glass dock of its own shape. The dock is
               its slot too: one size before, while and after the button loads, so nothing under it moves. It floats
               (sticky) at the bottom of a short window, the page passing under it: the way in is always in sight -->
          <div class="enter in" class:stuck style:--i={8} {@attach float}>
            {#if native.has('tglink')}
              <div class="dock glass glass-pill">
                <button class="apple tg fs-body" onclick={telegramSheet} disabled={busy}><Send size={18} />{t('logins.telegram')}</button>
                {#if busy}<span class="spinner" role="status" aria-label={t('web.loading')}><LoaderCircle size={20} /></span>{/if}
              </div>
            {:else if !widgetFailed}
              <div class="dock glass glass-pill">
                {#key retry}<div class="widget" class:ready class:busy {@attach attachWidget} inert={busy}></div>{/key}
                {#if busy}<span class="spinner" role="status" aria-label={t('web.loading')}><LoaderCircle size={20} /></span>{/if}
              </div>
            {:else}
              <p class="fs-sub" role="alert">{t('web.widgetFailed')}</p>
              <Button kind="plain" onclick={() => { widgetFailed = false; retry++; }}>{t('common.retry')}</Button>
            {/if}
            {#if !native.has('tglink')}
              <Button kind="glass" size="l" full onclick={byBot} disabled={busy}>{t('web.botLogin')}</Button>
              {#if botLogin}<p class="fs-sub dim" role="status">{t('web.botWaiting')}</p>{/if}
              {#if botExpired}<p class="fs-sub" role="alert">{t('web.botExpired')}</p>{/if}
            {/if}
            {#if native.has('apple')}
              <!-- the same dock and size as Telegram's button: neither way in is the lesser one (App Store 4.8) -->
              <div class="dock glass glass-pill">
                <button class="apple fs-body" onclick={apple} disabled={busy}>
                  <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M12.152 6.896c-.948 0-2.415-1.078-3.96-1.04-2.04.027-3.91 1.183-4.961 3.014-2.117 3.675-.546 9.103 1.519 12.09 1.013 1.454 2.208 3.09 3.792 3.039 1.52-.065 2.09-.987 3.935-.987 1.831 0 2.35.987 3.96.948 1.637-.026 2.676-1.48 3.676-2.948 1.156-1.688 1.636-3.325 1.662-3.415-.039-.013-3.182-1.221-3.22-4.857-.026-3.04 2.48-4.494 2.597-4.559-1.429-2.09-3.623-2.324-4.39-2.376-2-.156-3.675 1.09-4.61 1.09zM15.53 3.83c.843-1.012 1.4-2.427 1.245-3.83-1.207.052-2.662.805-3.532 1.818-.78.896-1.454 2.338-1.273 3.714 1.338.104 2.715-.688 3.559-1.701"/></svg>
                  {t('logins.apple')}
                </button>
              </div>
              <p class="fs-cap dim">{t('logins.appleNote')}</p>
            {/if}
            {#if loginFailed}<p class="fs-sub" role="alert">{t('web.signInFailed')}</p>{/if}
          </div>
          <p class="fine fs-cap in" style:--i={9}>{t('web.cookie')} <a href="/privacy?lang={i18n.lang}" target="_blank" rel="noopener">{t('web.policy')}</a></p>
          {#if onIos && !installed && !inApp}<a class="fine hint fs-cap in" style:--i={10} href="/install"><SquareArrowUp size={14} /><span>{t('web.install')}</span></a>{/if}
          {#if coding}
            <form class="code" onsubmit={byCode}>
              <!-- svelte-ignore a11y_autofocus -->
              <input class="fs-body" bind:value={code} autofocus autocomplete="off" autocapitalize="off" spellcheck="false"
                aria-label={t('web.code')} placeholder={t('web.code')} disabled={busy} />
              <Button kind="secondary" type="submit" loading={busy} disabled={!code.trim()}>{t('web.codeGo')}</Button>
            </form>
            {#if codeFailed}<p class="fine fs-cap" role="alert">{t('web.codeWrong')}</p>{/if}
          {:else}
            <button class="fine link fs-cap in" style:--i={11} type="button" onclick={() => (coding = true)}>{t('web.codeLink')}</button>
          {/if}
        {/if}
      </div>
    {/if}
  </main>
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
  /* the words rise one after another behind the mark, all inside ~1.4 s */
  .in { animation: up 640ms var(--ease-spring) both; animation-delay: calc(200ms + var(--i) * 60ms); }
  @keyframes up { from { opacity: 0; transform: translateY(16px); } }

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
  /* the button's slot, the size Telegram draws it (large: 238 x 40 at most): a quiet pill breathes there until the
     button has loaded, so the place is never empty and nothing jumps when it comes */
  .widget { position: relative; display: flex; justify-content: center; align-items: center; width: 238px; max-width: 100%; height: 40px;
    border-radius: var(--r-full); transition: opacity var(--t-base) var(--ease); }
  .widget::before { content: ''; position: absolute; inset: 0; border-radius: inherit; background: var(--fill); animation: breathe 1400ms ease-in-out infinite alternate; }
  .widget.ready::before { display: none; }
  .widget.busy { opacity: 0.35; }
  /* Apple's own look: black on a light page, white on a dark one (its guidelines), Telegram's button's size */
  .apple { display: flex; align-items: center; justify-content: center; gap: var(--s-2); width: 238px; max-width: 100%; height: 40px;
    border-radius: var(--r-full); background: var(--text); color: var(--bg); font-weight: 600; }
  .apple:disabled { opacity: 0.35; }
  /* the iPhone app's Telegram button (the system's sign-in sheet, not Telegram's iframe): the app's own blue */
  .tg { background: var(--accent); color: var(--on-accent); }
  /* color-scheme: else Chromium paints white corners behind the button in dark */
  .widget :global(iframe) { position: relative; display: block; max-width: 100%; border-radius: var(--r-full); color-scheme: light;
    opacity: 0; transition: opacity var(--t-slow) var(--ease); }
  .widget.ready :global(iframe) { opacity: 1; }
  @keyframes breathe { from { opacity: 0.45; } to { opacity: 1; } }

  .fine { max-width: 36ch; margin-top: var(--s-4); color: var(--text-3); font-weight: 450; line-height: 1.4; text-wrap: balance; }
  .fine a, a.fine { color: var(--text-2); text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 3px; }
  .hint { display: flex; align-items: center; justify-content: center; min-height: var(--tap); margin-top: var(--s-3); }
  .link { padding: 0; border: 0; background: none; color: var(--text-2); text-decoration: underline;
    text-decoration-color: var(--line-2); text-underline-offset: 3px; cursor: pointer; }
  /* the reviewer's code: a field and its button on one line, the dock's width */
  .code { display: flex; gap: var(--s-2); width: 100%; margin-top: var(--s-4); }
  .code input { flex: 1; min-width: 0; height: 44px; padding: 0 var(--s-4); border: 0; border-radius: var(--r-full); background: var(--fill);
    color: var(--text); outline: none; }
  .code input:focus-visible { box-shadow: 0 0 0 2px var(--accent); }
  .hint :global(svg) { display: inline; margin-inline-end: var(--s-1); vertical-align: -2px; }

  .spinner { position: absolute; display: flex; color: var(--text); animation: turn 900ms linear infinite; }
  @keyframes turn { to { transform: rotate(1turn); } }
  @media (prefers-reduced-motion: reduce) { .in, .spinner, .widget::before { animation: none; } }
</style>
