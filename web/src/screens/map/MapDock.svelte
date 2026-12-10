<script lang="ts">
  // The campus map's bottom (CampusMap.svelte): the credit line, and under the thumb one glass island, the search,
  // with the way out of the building at its end. Nothing else down here: the map closes by the app's one Back. It
  // steps aside while a card, the keypad or a route is up.
  import Search from '@lucide/svelte/icons/search';
  import DoorOpen from '@lucide/svelte/icons/door-open';
  import { t } from '../../lib/i18n/index.svelte';
  import { glass } from '../../ui/glass';

  let { away, busy, note, onexit, onfind }: { away: boolean; busy: boolean; note: string; onexit: () => void; onfind: () => void } = $props();
</script>

<p class="note" class:away>{note}</p>
<div class="dock" class:away inert={away}>
  <div class="bar glass glass-pill" use:glass={{ bloom: true }}>
    <button class="find" onclick={onfind}><Search size={20} /><span class="ellipsis">{t('map.find')}</span></button>
    <button class="out" class:busy aria-label={t('route.out')} aria-busy={busy} onclick={onexit}><DoorOpen size={20} /></button>
  </div>
</div>

<style>
  .note { position: absolute; z-index: 1; left: 0; right: 0; bottom: calc(var(--safe-bottom) + 72px); margin: 0; text-align: center; font: var(--type-cap); color: var(--text-3);
    transition: opacity var(--t-base); }
  .note.away { opacity: 0; pointer-events: none; }
  /* where the app's nav stands (Nav.svelte); no wider than a phone on a computer */
  .dock { position: absolute; z-index: 2; left: 16px; right: 16px; bottom: calc(var(--safe-bottom) + 10px); max-width: 480px; margin-inline: auto;
    transition: transform var(--t-slow) var(--ease-spring), opacity var(--t-base); }
  .dock.away { transform: translateY(130%); opacity: 0; pointer-events: none; }
  .bar { position: relative; height: var(--ctl-l); border-radius: var(--r-full); display: flex; align-items: stretch; }
  .find { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--s-2); padding: 0 var(--s-2) 0 var(--s-4); border-radius: var(--r-full) 0 0 var(--r-full);
    font: var(--type-row); color: var(--text-2); text-align: left; }
  .find :global(svg) { color: var(--text); flex: none; }
  /* the way out: the bar's own end, a hairline between it and the words */
  .out { position: relative; flex: none; width: 54px; display: grid; place-items: center; border-radius: 0 var(--r-full) var(--r-full) 0; color: var(--text);
    transition: opacity var(--t-fast); }
  .out::before { content: ''; position: absolute; left: 0; top: 14px; bottom: 14px; width: 0.5px; background: var(--separator); }
  .out.busy { opacity: 0.45; }
</style>
