<script lang="ts">
  // Floors and the menu share a row below the native/web header, leaving the plan a measured clear area.
  // The web app's pill carries the menu there; Telegram gets the local button.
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
  <span class="more"><Button kind="glass" size="m" round label={more.label} haspopup={more.haspopup} onclick={more.run}>
    {#snippet icon()}{#if more?.icon}<more.icon size={20} />{/if}{/snippet}
  </Button></span>
{/if}

<style>
  .side { position: absolute; z-index: 2; top: calc(max(8px, var(--safe-top) + (var(--tg-head) - 38px) / 2) + 38px + var(--s-2));
    left: var(--gutter); max-width: calc(100% - 80px); display: flex; transition: opacity var(--t-base), transform var(--t-slow) var(--ease-spring); }
  .side.away { opacity: 0; pointer-events: none; transform: translateY(-30px); }
  .more { position: absolute; z-index: 2; right: var(--gutter); display: inline-flex;
    top: calc(max(8px, var(--safe-top) + (var(--tg-head) - 38px) / 2) + 38px + var(--s-2)); }
</style>
