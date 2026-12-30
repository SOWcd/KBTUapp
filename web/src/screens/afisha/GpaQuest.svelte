<script lang="ts">
  // GPA Quest, an outside study game, whole over the app in a frame (its entries on Today, for testers: me.gpaquest).
  // A pane like any other: the capsule names it, Back (Telegram's, else ours) closes it and lands where it was opened.
  // Nothing of ours reaches the page: the bare address, no referrer, no messages either way; no sandbox (its sign-in and
  // saving need its own storage), `allow` only what its maker asked for.
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import { onMount } from 'svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { holdSwipes } from '../../lib/tg';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Pane from '../../ui/Pane.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';

  const GPAQUEST_URL = 'https://gpaquest.web.app/';
  let { overlay }: { overlay: Overlay } = $props();
  let phase = $state<'loading' | 'ready' | 'failed'>(globalThis.navigator?.onLine === false ? 'failed' : 'loading');
  // a frame from another site tells no failure (its error page loads too): no network, or no load in 20 s, is "could not open"
  $effect(() => {
    if (phase !== 'loading') return;
    const id = setTimeout(() => { if (phase === 'loading') phase = 'failed'; }, 20_000);
    return () => clearTimeout(id);
  });
  function retry() { phase = globalThis.navigator?.onLine === false ? 'failed' : 'loading'; } // the frame comes back new
  onMount(holdSwipes); // every drag is the game's while it is open
</script>

<Pane {overlay} title={t('gq.name')} icon={Gamepad2}>
  <div class="gq">
    {#if phase !== 'failed'}
      <iframe src={GPAQUEST_URL} title={t('gq.name')} allow="clipboard-write; web-share; autoplay; fullscreen" referrerpolicy="no-referrer"
        class:on={phase === 'ready'} onload={() => { if (phase === 'loading') phase = 'ready'; }}></iframe>
    {/if}
    {#if phase === 'loading'}<div class="wait"><Skeleton kind="lines" n={6} /></div>
    {:else if phase === 'failed'}<EmptyState title={t('gq.failed')} onretry={retry} />{/if}
  </div>
</Pane>

<style>
  /* under the top row (the capsule names the game), down to the home line's strip; edge to edge */
  .gq { position: absolute; inset: var(--page-top) 0 var(--safe-bottom); display: flex; flex-direction: column; justify-content: center; }
  iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; opacity: 0; transition: opacity var(--t-base) var(--ease); }
  iframe.on { opacity: 1; }
  .wait { position: absolute; inset: 0; padding: 0 var(--gutter); }
</style>
