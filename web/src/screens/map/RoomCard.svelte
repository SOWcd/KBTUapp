<script lang="ts">
  // The campus map's card for the room or place found (CampusMap.svelte): its name and floor (a tap there finds
  // another), when it is free by the timetable, and the way to it.
  import Search from '@lucide/svelte/icons/search';
  import RouteIcon from '@lucide/svelte/icons/route';
  import Button from '../../ui/Button.svelte';
  import MapSheet from './MapSheet.svelte';
  import { t } from '../../lib/i18n/index.svelte';

  let { title, floor, line, busy, under, onfind, onclose, onroute }: {
    title: string; floor: string; line: string; busy: boolean; under: boolean /* the keypad is over it */; onfind: () => void; onclose: () => void; onroute: () => void;
  } = $props();
</script>

<MapSheet {onclose} {under}>
  {#snippet head()}
    <!-- the place itself is the way to another one (an "Other" button beside the route looked wrong); no coloured "B"
         badge before it (owner, Dec 5: no coloured tiles), the name alone -->
    <button class="find press" onclick={onfind} aria-label={t('map.other')}>
      <span class="rt"><b>{title}</b><small class="ellipsis">{floor}</small></span>
      <Search size={18} />
    </button>
  {/snippet}
  {#if line}<p class="fl">{line}</p>{/if}
  <Button size="l" full loading={busy} onclick={onroute}>{#snippet icon()}<RouteIcon size={18} />{/snippet}{t('map.routeHere')}</Button>
</MapSheet>

<style>
  .find { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--s-3); padding: var(--s-2) var(--s-4); border-radius: var(--in);
    background: var(--fill); color: var(--text-3); text-align: left; }
  .rt { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .rt b { font: var(--type-heading); letter-spacing: var(--track-heading); color: var(--text); display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; } /* a long name whole, on two lines */
  .rt small { font: var(--type-sub); color: var(--text-2); }
  .fl { margin: 0 var(--s-1) var(--s-3); font: var(--type-body); color: var(--text-2); }
</style>
