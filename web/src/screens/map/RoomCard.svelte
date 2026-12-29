<script lang="ts">
  // The campus map's card for the room or place found (CampusMap.svelte): a glass island that says where it is (its
  // name and floor; a tap there finds another) and leads there, in one row, so the map keeps its room. When the
  // timetable knows, a line under the row: free or busy until when.
  import RouteIcon from '@lucide/svelte/icons/route';
  import Button from '../../ui/Button.svelte';
  import MapSheet from './MapSheet.svelte';
  import { t } from '../../lib/i18n/index.svelte';

  let { title, floor, line, busy, under, onfind, onclose, onroute }: {
    title: string; floor: string; line: string; busy: boolean; under: boolean /* the keypad is over it */; onfind: () => void; onclose: () => void; onroute: () => void;
  } = $props();
</script>

<MapSheet island {onclose} {under}>
  {#snippet head()}
    <!-- the place itself is the way to another one (an "Other" button beside the route looked wrong); its name alone:
         no box or search glass around it (it read as a search field), no coloured badge before it (owner, Dec 5) -->
    <button class="find press" onclick={onfind} aria-label={t('map.other')}><b>{title}</b><small class="ellipsis">{floor}</small></button>
    <!-- the one action, as wide as its word: a full-width slab outweighed the map. Its full name stays for a screen reader -->
    <span class="go"><Button label={t('map.routeHere')} loading={busy} onclick={onroute}>{#snippet icon()}<RouteIcon size={18} />{/snippet}{t('map.route')}</Button></span>
  {/snippet}
  {#if line}<p class="fl">{line}</p>{/if}
</MapSheet>

<style>
  .find { flex: 1; min-width: 0; min-height: var(--ctl-m); display: flex; flex-direction: column; justify-content: center; gap: 2px; padding: 0 var(--s-1) 0 var(--s-2);
    border-radius: var(--r-m); text-align: left; }
  .find b { font: 600 var(--fs-card)/1.2 var(--font-text); color: var(--text); display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; } /* a long name whole, on two lines */
  .find small { font: var(--type-sub); color: var(--text-2); }
  .go { display: inline-flex; flex: none; }
  .fl { margin: 0 var(--s-2); font: var(--type-sub); color: var(--text-2); }
  /* a narrow phone (the island's inside under 315: a screen under 360): the name keeps its room, the action is its mark
     in a circle (as a step's "next") */
  @container (max-width: 314px) {
    .go :global(.btn) { width: var(--ctl-m); padding: 0; }
    .go :global(.lbl) { display: none; }
    .go :global(.ic) { margin: 0; }
  }
</style>
