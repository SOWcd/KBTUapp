<script lang="ts">
  // GPA Quest, an outside study game, whole over the app in a frame (its entries on Today, for testers: me.gpaquest).
  // A pane like any other: the capsule names it, Back (Telegram's, else ours) closes it and lands where it was opened.
  // The page gets two numbers in its address and nothing else of ours, no referrer, no messages either way: how many px of
  // its top our capsule covers and of its foot the home line (it reads up to 140 and 80). The sandbox leaves it its own
  // storage and its sign-in window, never the app's own window (no top navigation), `allow` only what its maker asked for.
  // The game has the whole screen, edge to edge, and keeps its own words clear of both; Telegram's row and the status bar
  // take its header's colour (owner, Dec 30).
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import { onMount } from 'svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { paintFor, theme } from '../../lib/state/theme.svelte';
  import { holdSwipes, paint } from '../../lib/tg';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Pane from '../../ui/Pane.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';

  const GPAQUEST_URL = 'https://gpaquest.web.app/';
  let { overlay }: { overlay: Overlay } = $props();
  let el: HTMLDivElement, src = $state('');
  onMount(() => { // this phone's own insets, as .gq's padding resolves them; once: a new address would start the game over
    const c = getComputedStyle(el), px = (v: string, max: number) => Math.min(max, Math.ceil(parseFloat(v) || 0));
    src = `${GPAQUEST_URL}?top=${px(c.paddingTop, 140)}&bottom=${px(c.paddingBottom, 80)}`;
  });
  let phase = $state<'loading' | 'ready' | 'failed'>(globalThis.navigator?.onLine === false ? 'failed' : 'loading');
  // a frame from another site tells no failure (its error page loads too): no network, or no load in 20 s, is "could not open"
  $effect(() => {
    if (phase !== 'loading') return;
    const id = setTimeout(() => { if (phase === 'loading') phase = 'failed'; }, 20_000);
    return () => clearTimeout(id);
  });
  function retry() { phase = globalThis.navigator?.onLine === false ? 'failed' : 'loading'; } // the frame comes back new
  $effect(() => { if (phase === 'ready') { const c = getComputedStyle(document.documentElement), of = (n: string) => c.getPropertyValue(n).trim(); paint(of('--gpaquest-head'), of('--gpaquest-foot')); return () => paintFor(theme.current); } });
  onMount(holdSwipes); // every drag is the game's while it is open
</script>

<Pane {overlay} title={t('gq.name')} icon={Gamepad2}>
  <div class="gq" class:on={phase === 'ready'} bind:this={el}>
    {#if src && phase !== 'failed'}
      <iframe {src} title={t('gq.name')} allow="clipboard-write; web-share; autoplay; fullscreen" referrerpolicy="no-referrer"
        sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox"
        class:on={phase === 'ready'} onload={() => { if (phase === 'loading') phase = 'ready'; }}></iframe>
    {/if}
    {#if phase === 'loading'}<div class="wait"><Skeleton kind="lines" n={6} /></div>
    {:else if phase === 'failed'}<EmptyState title={t('gq.failed')} onretry={retry} />{/if}
  </div>
</Pane>

<style>
  .gq { position: absolute; inset: 0; padding: calc(var(--head-bottom) + 6px) 0 var(--safe-bottom); display: flex; flex-direction: column; justify-content: center; }
  :global(.pane:has(.gq.on)) { --status-ground: var(--gpaquest-head); } /* the Home Screen app's strip (lib/statusColor.ts) */
  iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; opacity: 0; transition: opacity var(--t-base) var(--ease); }
  iframe.on { opacity: 1; }
  .wait { position: absolute; inset: var(--page-top) 0 0; padding: 0 var(--gutter); }
</style>
