<script lang="ts">
  // GPA Quest, an outside study game, whole over the app in a frame (its entries on Today, for testers: me.gpaquest).
  // A pane like any other: the capsule names it, Back (Telegram's, else ours) closes it and lands where it was opened.
  // The page gets two numbers in its address, no referrer: how many px of its top our capsule covers and of its foot the
  // home line (it reads up to 140 and 80). The sandbox leaves it its own storage and its sign-in window, never the app's
  // own window (no top navigation), `allow` only what its maker asked for.
  // Its sign-in (me.gqSignin, server logic/gpaquest.py): our sheet asks once, before the game loads (nothing of it behind,
  // no guest account flashing); then to each {type:'gpaquest-ready'} from that frame's window at that exact origin the
  // answer is {type:'kbtu-pass', pass}, a new pass for me after my yes, else null, posted to that origin alone. The pass
  // is never kept. "Play without signing in" holds while the pane is open. Off: no listener, no sheet, nothing sent.
  // The game has the whole screen, edge to edge, and keeps its own words clear of both; Telegram's row and the status bar
  // take its header's colour (owner, Dec 30).
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import { onMount } from 'svelte';
  import badge from '../../assets/gpaquest/badge.webp';
  import { api, ApiErr } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { paintFor, theme } from '../../lib/state/theme.svelte';
  import { holdSwipes, openLink, paint } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Pane from '../../ui/Pane.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';

  const GPAQUEST_URL = 'https://gpaquest.web.app/';
  const ORIGIN = 'https://gpaquest.web.app';
  const LINKS = [['gq.siPrivacy', `${GPAQUEST_URL}privacy/`], ['gq.siRules', `${GPAQUEST_URL}pravila/`]] as const;
  let { overlay }: { overlay: Overlay } = $props();
  let el: HTMLDivElement, frame = $state<HTMLIFrameElement>(), src = $state('');
  const signin = !!session.me?.gqSignin; // as the pane opened
  let answer = $state<'ask' | 'yes' | 'no'>(!signin ? 'no' : session.me?.gqConsent === true ? 'yes' : 'ask');
  let agreed: Promise<unknown> = Promise.resolve();
  let held: Window | null = null; // the frame that already has a pass
  let asking: Promise<string | null> | null = null; // readies close together share one pass request

  onMount(() => { // this phone's own insets, as .gq's padding resolves them; once: a new address would start the game over
    const c = getComputedStyle(el), px = (v: string, max: number) => Math.min(max, Math.ceil(parseFloat(v) || 0));
    src = `${GPAQUEST_URL}?top=${px(c.paddingTop, 140)}&bottom=${px(c.paddingBottom, 80)}`;
  });
  onMount(() => { // before the frame exists, gone with the pane
    if (!signin) return;
    const onMessage = (e: MessageEvent) => {
      const win = frame?.contentWindow;
      if (e.origin !== ORIGIN || !win || e.source !== win || (e.data as { type?: unknown } | null)?.type !== 'gpaquest-ready') return;
      void give(win);
    };
    addEventListener('message', onMessage);
    return () => removeEventListener('message', onMessage);
  });
  async function give(win: Window) {
    let pass: string | null = null;
    if (answer === 'yes') {
      try { pass = await (asking ??= agreed.then(() => api.gqPass()).then((r) => r.pass).finally(() => { asking = null; })); } catch (e) {
        if (e instanceof ApiErr && e.code === 'rate_limited' && held === win) return; // too many asks: the pass already given stands, never a guest after it
        pass = null; // any other failure: a guest
      }
    }
    // the same frame, the pane open (a navigation inside the frame keeps its window: postMessage's origin is the guard)
    if (frame?.contentWindow === win) { if (pass) held = win; win.postMessage({ type: 'kbtu-pass', pass }, ORIGIN); }
  }
  function signIn() {
    answer = 'yes';
    if (session.me) session.me.gqConsent = true;
    agreed = api.gqAgree().catch(() => { if (session.me) delete session.me.gqConsent; });
  }

  let phase = $state<'loading' | 'ready' | 'failed'>(globalThis.navigator?.onLine === false ? 'failed' : 'loading');
  // a frame from another site tells no failure (its error page loads too): no network, or no load in 20 s, is "could not open"
  $effect(() => {
    if (phase !== 'loading' || answer === 'ask') return;
    const id = setTimeout(() => { if (phase === 'loading') phase = 'failed'; }, 20_000);
    return () => clearTimeout(id);
  });
  function retry() { phase = globalThis.navigator?.onLine === false ? 'failed' : 'loading'; } // the frame comes back new
  $effect(() => { if (phase === 'ready') { const c = getComputedStyle(document.documentElement), of = (n: string) => c.getPropertyValue(n).trim(); paint(of('--gpaquest-head'), of('--gpaquest-foot')); return () => paintFor(theme.current); } });
  onMount(holdSwipes); // every drag is the game's while it is open
</script>

<Pane {overlay} title={t('gq.name')} icon={Gamepad2}>
  <div class="gq" class:on={phase === 'ready'} bind:this={el}>
    {#if answer === 'ask'}
      <section class="ask" aria-labelledby="gq-ask">
        <img src={badge} alt="" />
        <h2 id="gq-ask">{t('gq.siTitle')}</h2>
        <p>{t('gq.siText')}</p>
        <p class="links">
          {#each LINKS as [key, url], i}{#if i}<span aria-hidden="true">&nbsp;·{' '}</span>{/if}<a href={url} onclick={(e) => { e.preventDefault(); openLink(url); }}>{t(key)}</a>{/each}
        </p>
        <div class="acts">
          <Button kind="primary" size="l" full onclick={signIn}>{t('gq.siOk')}</Button>
          <Button kind="plain" size="l" full onclick={() => { answer = 'no'; }}>{t('gq.siGuest')}</Button>
        </div>
      </section>
    {:else}
      {#if src && phase !== 'failed'}
        <iframe {src} title={t('gq.name')} allow="clipboard-write; web-share; autoplay; fullscreen" referrerpolicy="no-referrer" bind:this={frame}
          sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox"
          class:on={phase === 'ready'} onload={() => { if (phase === 'loading') phase = 'ready'; }}></iframe>
      {/if}
      {#if phase === 'loading'}<div class="wait"><Skeleton kind="lines" n={6} /></div>
      {:else if phase === 'failed'}<EmptyState title={t('gq.failed')} onretry={retry} />{/if}
    {/if}
  </div>
</Pane>

<style>
  .gq { position: absolute; inset: 0; padding: calc(var(--head-bottom) + 6px) 0 var(--safe-bottom); display: flex; flex-direction: column; justify-content: center; }
  :global(.pane:has(.gq.on)) { --status-ground: var(--gpaquest-head); } /* the Home Screen app's strip (lib/statusColor.ts) */
  iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; opacity: 0; transition: opacity var(--t-base) var(--ease); }
  iframe.on { opacity: 1; }
  .wait { position: absolute; inset: var(--page-top) 0 0; padding: 0 var(--gutter); }
  .ask { margin-top: auto; padding: var(--s-6) var(--gutter) var(--s-4); overflow-y: auto; display: flex; flex-direction: column; gap: var(--s-3); }
  .ask img { width: var(--ctl-l); height: var(--ctl-l); border-radius: var(--r-s); }
  .ask h2 { margin: var(--s-2) 0 0; font: var(--type-section); letter-spacing: var(--track-section); color: var(--text); }
  .ask p { margin: 0; font: var(--type-body); color: var(--text-2); }
  .ask .links a { color: var(--text); font-weight: 600; text-decoration: none; }
  .acts { margin-top: var(--s-4); display: flex; flex-direction: column; gap: var(--s-1); }
</style>
