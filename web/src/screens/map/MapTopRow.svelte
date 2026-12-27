<script lang="ts">
  // The campus map's top (CampusMap.svelte). The floors (FloorRail, .side) sit in the header's own row, between
  // Telegram's Back and its menu (or the web app's side pills), where our capsule stands on the other screens: no empty
  // strip under that row. At the right, one "more" button for everything else of the map's (CampusMap's menu): in the
  // row itself, or right under Telegram's own buttons where they hold that corner (fullscreen). The web app's pill is
  // that button there (no local action). The camera rests the plan below .side (mapCamera.ts).
  import type { menuAction } from '../../ui/menu';
  import Button from '../../ui/Button.svelte';
  import FloorRail from './FloorRail.svelte';

  let { knob = $bindable(), onWay, floors, routeFloors, cur, kp, dragging, swipeable, swiped, onpick, more }: {
    knob: HTMLSpanElement | undefined; onWay: boolean; floors: number[]; routeFloors: Set<number>; cur: number; kp: number; dragging: boolean;
    swipeable: (el: HTMLElement) => { destroy: () => void }; swiped: () => boolean; onpick: (n: number) => void; more: ReturnType<typeof menuAction>;
  } = $props();
</script>

<!-- on the way the floors move into the step card -->
<div class="side" class:away={onWay} inert={onWay}><FloorRail head bind:knob {floors} {routeFloors} {cur} {kp} {dragging} {swipeable} {swiped} {onpick} /></div>
{#if more}
  <span class="more"><Button kind="glass" size="s" round label={more.label} haspopup={more.haspopup} onclick={more.run}>
    {#snippet icon()}{#if more?.icon}<more.icon size={20} />{/if}{/snippet}
  </Button></span>
{/if}

<style>
  /* the header's row: the capsule's place (ui/Capsule .cap) at the side pills' height (34 in its 38), 99 px a side left to Telegram's buttons */
  .side { --row: calc(max(8px, var(--safe-top) + (var(--tg-head) - 38px) / 2) + 2px); position: absolute; z-index: 2; top: var(--row); left: 50%;
    translate: -50% 0; max-width: calc(100vw - 198px); display: flex; transition: opacity var(--t-base), transform var(--t-slow) var(--ease-spring); }
  /* a phone too narrow for six floors between Telegram's buttons (under 24 px each): the row below, in line with "more" there */
  @media (max-width: 347px) { .side { top: calc(var(--row) + 38px + var(--s-2)); max-width: none; } }
  .side.away { opacity: 0; pointer-events: none; transform: translateY(-30px); }
  /* in the row (36 in its 38); Telegram fullscreen (--tg-head above 0): a step down, under Telegram's own menu */
  .more { position: absolute; z-index: 2; right: 12px; display: inline-flex;
    top: calc(max(8px, var(--safe-top) + (var(--tg-head) - 38px) / 2) + 1px + min(var(--tg-head) * 99, 38px + var(--s-2))); }
</style>
