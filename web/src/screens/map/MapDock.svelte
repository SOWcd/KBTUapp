<script lang="ts">
  // The campus map's bottom (CampusMap.svelte): the credit line, and under the thumb one small glass pill in the
  // middle, the search. It opens the keypad, where the way out of the building is too. Nothing else down here: the map
  // closes by the app's one Back. A solid sheet (the room's card, the keypad, the ways) simply covers it; under a glass
  // card (a route's step, an end being picked) it fades away (`away`). A new credit melts into the old one's place.
  import Search from '@lucide/svelte/icons/search';
  import { t } from '../../lib/i18n/index.svelte';
  import { fade } from 'svelte/transition';
  import { glass } from '../../ui/glass';
  import { motion } from '../../ui/motion';

  // quiet: our own line steps aside while the plan runs under it; another map's credit stays, on its plate
  let { away, covered, quiet, note, onfind }: { away: boolean; covered: boolean; quiet: boolean; note: string; onfind: () => void } = $props();
</script>

{#key note}<p class="note" class:away={away || quiet} transition:fade={{ duration: motion().base }}>{note}</p>{/key}
<div class="dock" class:away inert={away || covered}>
  <button class="find glass glass-pill" use:glass={{ bloom: true }} onclick={onfind}><Search size={17} strokeWidth={2.4} /><span class="ellipsis">{t('map.find')}</span></button>
</div>

<style>
  /* on a plate of the map's own ground: a room's number passes under it, never through its words */
  .note { position: absolute; z-index: 1; left: 50%; bottom: calc(var(--float-bottom) + 52px); translate: -50%; width: max-content; max-width: calc(100% - 32px); margin: 0; padding: 2px var(--s-2);
    border-radius: var(--r-full); background: var(--map-ground); text-align: center; font: var(--type-cap); color: var(--text-3);
    transition: opacity var(--t-base); }
  .note.away { opacity: 0; pointer-events: none; }
  /* where the app's nav stands (Nav.svelte), as wide as its words */
  .dock { position: absolute; z-index: 2; left: 16px; right: 16px; bottom: var(--float-bottom); display: flex; justify-content: center; pointer-events: none;
    transition: opacity var(--t-base); }
  .dock.away { opacity: 0; }
  .find { min-width: 0; height: var(--ctl-m); padding: 0 var(--s-5) 0 var(--s-4); border-radius: var(--r-full); display: flex; align-items: center; gap: var(--s-2);
    font: 600 var(--fs-body)/1.3 var(--font-text); letter-spacing: -0.005em; color: var(--text); pointer-events: auto; }
  .find :global(svg) { flex: none; }
</style>
