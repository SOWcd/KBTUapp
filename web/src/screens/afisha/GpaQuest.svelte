<script lang="ts">
  // GPA Quest, an outside study game, whole over the app in a frame (its entries on Today, for testers: me.gpaquest).
  // A pane like any other: the capsule names it, Back (Telegram's, else ours) closes it and lands where it was opened.
  // Nothing of ours reaches the page: the bare address, no referrer, no messages either way; the sandbox leaves it its own
  // storage and its sign-in window, never the app's own window (no top navigation), `allow` only what its maker asked for.
  // It reads as one screen with the game: the top row stands on the game's own header colour (Telegram's row and the status
  // bar too), and the game's bottom bar goes down to the screen's edge, its words clear of the home line (owner, Dec 30).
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
  <div class="gq" class:on={phase === 'ready'}>
    {#if phase !== 'failed'}
      <iframe src={GPAQUEST_URL} title={t('gq.name')} allow="clipboard-write; web-share; autoplay; fullscreen" referrerpolicy="no-referrer"
        sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox"
        class:on={phase === 'ready'} onload={() => { if (phase === 'loading') phase = 'ready'; }}></iframe>
    {/if}
    {#if phase === 'loading'}<div class="wait"><Skeleton kind="lines" n={6} /></div>
    {:else if phase === 'failed'}<EmptyState title={t('gq.failed')} onretry={retry} />{/if}
  </div>
</Pane>

<style>
  /* the game stands under the capsule, on its own colours: its header's above, its bottom bar's below. --low: its bar's words
     end 10 px over the frame's foot, the home line is 13 px high; a strip taller than 40 px is Android's three buttons */
  .gq { --low: max(min(var(--safe-bottom), 8px), min(calc((var(--safe-bottom) - 40px) * 99), var(--safe-bottom)));
    position: absolute; inset: 0; padding-top: var(--page-top); display: flex; flex-direction: column; justify-content: center; }
  .gq.on { background: linear-gradient(var(--gpaquest-head) 50%, var(--gpaquest-foot) 50%); }
  iframe { position: absolute; inset: calc(var(--head-bottom) + 6px) 0 var(--low); width: 100%; height: calc(100% - var(--head-bottom) - 6px - var(--low)); border: 0; opacity: 0; transition: opacity var(--t-base) var(--ease); }
  iframe.on { opacity: 1; }
  .wait { position: absolute; inset: var(--page-top) 0 0; padding: 0 var(--gutter); }
</style>
