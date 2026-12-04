<script lang="ts">
  // The campus map's sheet (the room found, the keypad, the ways): a solid card floating clear of the screen's sides
  // and bottom with every corner round, as the app's partial sheets do (ui/Sheet); its head is the caller's, the close
  // button beside it. It covers the map's bottom (data-cover: the map frames what it finds above it). `label` makes it
  // a dialog over a scrim, and a tap on the scrim closes it. --in: the radius of what sits right inside its padding.
  import type { Snippet } from 'svelte';
  import X from '@lucide/svelte/icons/x';
  import IconButton from '../../ui/IconButton.svelte';
  import { t } from '../../lib/i18n/index.svelte';

  let { label, onclose, head, children }: { label?: string; onclose: () => void; head: Snippet; children: Snippet } = $props();
</script>

{#if label}<div class="scrim" onclick={onclose} aria-hidden="true"></div>{/if}
<div class="msheet" class:over={!!label} data-cover role={label ? 'dialog' : undefined} aria-label={label}>
  <div class="head">{@render head()}<IconButton icon={X} label={t('common.close')} size="s" onclick={onclose} /></div>
  {@render children()}
</div>

<style>
  .scrim { position: absolute; inset: 0; z-index: 5; background: var(--scrim); animation: fade var(--t-base) ease-out both; }
  .msheet { --gap: 6px; --in: calc(var(--r-xl) + var(--gap) - var(--s-3)); position: absolute; z-index: 4; left: var(--gap); right: var(--gap); bottom: var(--gap);
    padding: var(--s-3) var(--s-3) max(var(--s-3), var(--safe-bottom)); border-radius: calc(var(--r-xl) + var(--gap)); background: var(--sheet); color: var(--text);
    box-shadow: inset 0 1px 0 var(--line-2), var(--elev-4); animation: rise var(--t-slow) var(--ease-spring); }
  .msheet.over { z-index: 6; }
  .head { display: flex; align-items: center; gap: var(--s-3); margin-bottom: var(--s-3); }
  @keyframes rise { from { transform: translate3d(0, calc(100% + 12px), 0); } }
  @keyframes fade { from { opacity: 0; } }
  @media (prefers-reduced-motion: reduce) { .msheet { animation: none; } }
</style>
