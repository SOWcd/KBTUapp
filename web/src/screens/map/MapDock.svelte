<script lang="ts">
  // The campus map's bottom (CampusMap.svelte): the credit line, and under the thumb three glass islands of one
  // height: the way out, the search, and the map's own round button (a tap there closes the map, as the nav's opened
  // it; the iris closes into it, mapIris.ts finds it as .shut). They step aside while a card, the keypad or a route is up.
  import Search from '@lucide/svelte/icons/search';
  import MapIcon from '@lucide/svelte/icons/map';
  import DoorOpen from '@lucide/svelte/icons/door-open';
  import Button from '../../ui/Button.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { glass } from '../../ui/glass';

  let { away, busy, note, onexit, onfind, onclose }: {
    away: boolean; busy: boolean; note: string; onexit: () => void; onfind: () => void; onclose: () => void;
  } = $props();
</script>

<p class="note" class:away>{note}</p>
<div class="dock" class:away inert={away}>
  <Button kind="glass" size="l" round label={t('route.out')} loading={busy} onclick={onexit}>{#snippet icon()}<DoorOpen size={22} />{/snippet}</Button>
  <button class="bar glass glass-pill press" use:glass={{ bloom: true }} onclick={onfind}><Search size={20} /><span class="ellipsis">{t('map.find')}</span></button>
  <span class="shut"><Button kind="glass" size="l" round label={t('common.close')} onclick={onclose}>{#snippet icon()}<MapIcon size={22} />{/snippet}</Button></span>
</div>

<style>
  .note { position: absolute; z-index: 1; left: 0; right: 0; bottom: calc(var(--safe-bottom) + 72px); margin: 0; text-align: center; font: var(--type-cap); color: var(--text-3);
    transition: opacity var(--t-base); }
  .note.away { opacity: 0; pointer-events: none; }
  /* where the app's nav and its map button stand (Nav.svelte), so the closing circle ends on this one */
  .dock { position: absolute; z-index: 2; left: 16px; right: 16px; bottom: calc(var(--safe-bottom) + 10px); display: flex; align-items: center; gap: var(--s-2);
    transition: transform var(--t-slow) var(--ease-spring), opacity var(--t-base); }
  .dock.away { transform: translateY(130%); opacity: 0; pointer-events: none; }
  .bar { flex: 1; min-width: 0; height: var(--ctl-l); border-radius: var(--r-full); display: flex; align-items: center; gap: var(--s-2); padding: 0 var(--s-4);
    font: var(--type-row); color: var(--text-2); }
  .bar :global(svg) { color: var(--text); flex: none; }
  .shut { display: inline-flex; flex: none; }
</style>
