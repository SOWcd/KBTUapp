<script lang="ts">
  // The campus map's bottom (CampusMap.svelte): the credit line, and under the thumb one small glass pill in the
  // middle, the search. It opens the keypad, where the way out of the building is too. Nothing else down here: the map
  // closes by the app's one Back. It steps aside while a card, the keypad or a route is up.
  import Search from '@lucide/svelte/icons/search';
  import { t } from '../../lib/i18n/index.svelte';
  import { glass } from '../../ui/glass';

  // quiet: our own line steps aside while the plan runs under it; another map's credit stays, on its plate
  let { away, quiet, note, onfind }: { away: boolean; quiet: boolean; note: string; onfind: () => void } = $props();
</script>

<p class="note" class:away={away || quiet}>{note}</p>
<div class="dock" class:away inert={away}>
  <button class="find glass glass-pill" use:glass={{ bloom: true }} onclick={onfind}><Search size={17} strokeWidth={2.4} /><span class="ellipsis">{t('map.find')}</span></button>
</div>

<style>
  /* on a plate of the map's own ground: a room's number passes under it, never through its words */
  .note { position: absolute; z-index: 1; left: 50%; bottom: calc(var(--safe-bottom) + 62px); translate: -50%; width: max-content; max-width: calc(100% - 32px); margin: 0; padding: 2px var(--s-2);
    border-radius: var(--r-full); background: var(--map-ground); text-align: center; font: var(--type-cap); color: var(--text-3);
    transition: opacity var(--t-base); }
  .note.away { opacity: 0; pointer-events: none; }
  /* where the app's nav stands (Nav.svelte), as wide as its words */
  .dock { position: absolute; z-index: 2; left: 16px; right: 16px; bottom: calc(var(--safe-bottom) + 10px); display: flex; justify-content: center; pointer-events: none;
    transition: transform var(--t-slow) var(--ease-spring), opacity var(--t-base); }
  .dock.away { transform: translateY(130%); opacity: 0; }
  .find { min-width: 0; height: var(--ctl-m); padding: 0 var(--s-5) 0 var(--s-4); border-radius: var(--r-full); display: flex; align-items: center; gap: var(--s-2);
    font: 600 var(--fs-body)/1.3 var(--font-text); letter-spacing: -0.005em; color: var(--text); pointer-events: auto; }
  .find :global(svg) { flex: none; }
</style>
