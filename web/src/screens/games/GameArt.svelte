<script lang="ts">
  // A game's drawing for its card in the picker (Games.svelte): one idea each, in the card's own ink, never a coloured
  // tile. Spy: one among the players; Mafia: the city asleep, one window lit; Alias: one explains, one guesses.
  let { id }: { id: 'spy' | 'mafia' | 'alias' | 'chess' } = $props();
</script>

{#if id === 'spy'}
  <svg aria-hidden="true" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <g opacity=".34"><circle cx="21" cy="32" r="9"/><circle cx="47" cy="32" r="9"/><circle cx="73" cy="32" r="9"/><circle cx="99" cy="32" r="9"/>
    <circle cx="21" cy="62" r="9"/><circle cx="47" cy="62" r="9"/><circle cx="99" cy="62" r="9"/>
    <circle cx="21" cy="92" r="9"/><circle cx="47" cy="92" r="9"/><circle cx="73" cy="92" r="9"/><circle cx="99" cy="92" r="9"/></g>
    <circle cx="73" cy="64" r="9" fill="currentColor"/>
    <path d="M65.500 53l2-9h11l2 9z" fill="currentColor"/><path d="M59 53.500h28" stroke-width="2.5"/>
  </svg>
{:else if id === 'mafia'}
  <svg aria-hidden="true" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M84 14a23 23 0 1 0 22 30 18 18 0 0 1-22-30z" fill="currentColor" stroke="none"/>
    <g fill="currentColor" stroke="none" opacity=".5"><circle cx="24" cy="22" r="1.500"/><circle cx="44" cy="40" r="1"/><circle cx="14" cy="52" r="1"/><circle cx="52" cy="14" r="1"/></g>
    <path opacity=".34" d="M2 112V88h16v-14h14v12h12V62h18v22h12V74h14v16h12V68h16v44"/>
    <g fill="currentColor" stroke="none"><rect opacity=".34" x="49" y="69" width="3.500" height="4.500" rx=".8"/><rect opacity=".34" x="25" y="80" width="3.500" height="4.500" rx=".8"/><rect opacity=".34" x="107" y="75" width="3.500" height="4.500" rx=".8"/><rect opacity=".34" x="81" y="81" width="3.500" height="4.500" rx=".8"/>
    <rect x="55.500" y="78" width="3.500" height="4.500" rx=".8"/></g>
  </svg>
{:else if id === 'alias'}
  <svg aria-hidden="true" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <g opacity=".34"><path d="M24 16h46a14 14 0 0 1 14 14v16a14 14 0 0 1-14 14H40L24 72V60a14 14 0 0 1-14-14V30a14 14 0 0 1 14-14z"/><path d="M26 32h34M26 44h20" stroke-width="2.5"/></g>
    <path d="M96 54H58a14 14 0 0 0-14 14v14a14 14 0 0 0 14 14h26l14 12V96a14 14 0 0 0 12-14V68a14 14 0 0 0-14-14z" fill="currentColor" stroke="none"/>
    <g class="cut" stroke="none"><circle cx="63" cy="75" r="3"/><circle cx="77" cy="75" r="3"/><circle cx="91" cy="75" r="3"/></g>
  </svg>
{:else if id === 'chess'}
  <svg aria-hidden="true" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <g opacity=".34"><rect x="8" y="12" width="30" height="30" rx="7"/><rect x="44" y="48" width="30" height="30" rx="7"/><rect x="8" y="84" width="30" height="30" rx="7"/><rect x="80" y="12" width="30" height="30" rx="7"/></g>
    <g opacity=".12" fill="currentColor" stroke="none"><rect x="44" y="12" width="30" height="30" rx="7"/><rect x="8" y="48" width="30" height="30" rx="7"/><rect x="80" y="48" width="30" height="30" rx="7"/><rect x="44" y="84" width="30" height="30" rx="7"/></g>
    <g transform="translate(22 8) scale(2.3)" fill="currentColor" stroke="currentColor" stroke-width=".9">
      <path d="M22 10c10.500 1 16.500 8 16 29H15c0-9 10-6.500 8-21"/>
      <path d="M24 18c.380 2.910-5.550 7.370-8 9-3 2-2.820 4.340-5 4-1.042-.940 1.410-3.040 0-3-1 0 .190 1.230-1 2-1 0-4.003 1-4-4 0-2 6-12 6-12s1.890-1.900 2-3.500c-.730-.994-.500-2-.500-3 1-1 3 2.500 3 2.500h2s.780-1.992 2.500-3c1 0 1 3 1 3"/>
    </g>
    <circle class="cut" cx="43.300" cy="66.700" r="1.600" stroke="none"/>
  </svg>
{/if}

<style>
  svg { width: 100%; height: 100%; }
  .cut { fill: var(--sheet); } /* holes in a solid shape: the sheet shows through */
</style>
