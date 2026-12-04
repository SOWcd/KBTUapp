<script lang="ts">
  // The campus map's top (CampusMap.svelte): one row of glass islands: the maps (the app's pull-down grows out of the
  // button), the floors (FloorRail) and the light/dark switch; under the maps button the "free now" and "the 2023
  // plan as given" switches. The camera rests the plan below where .side starts (mapCamera.ts).
  import Sun from '@lucide/svelte/icons/sun';
  import Moon from '@lucide/svelte/icons/moon';
  import Layers from '@lucide/svelte/icons/layers';
  import Button from '../../ui/Button.svelte';
  import { menu } from '../../ui/menu';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { glass } from '../../ui/glass';
  import type { Theme } from '../../lib/state/theme.svelte';
  import type { Ver } from '../../lib/mapgl';
  import FloorRail from './FloorRail.svelte';

  let { knob = $bindable(), orig = $bindable(), free, freeOn, ontogglefree, onWay, ver, vers, onver, floors, routeFloors, cur, kp, dragging, swipeable, swiped, onpick, look, onflip }: {
    knob: HTMLSpanElement | undefined; orig: boolean; free: boolean; freeOn: boolean; ontogglefree: () => void; onWay: boolean; ver: Ver; vers: Ver[]; onver: (v: Ver) => void;
    floors: number[]; routeFloors: Set<number>; cur: number; kp: number; dragging: boolean;
    swipeable: (el: HTMLElement) => { destroy: () => void }; swiped: () => boolean; onpick: (n: number) => void;
    look: Theme; onflip: (from: Element) => void;
  } = $props();
  const maps = (e: MouseEvent) => menu(e.currentTarget as Element, vers.map((v) => ({ label: t(`map.ver.${v}` as 'map.ver.main'), checked: ver === v, onselect: () => onver(v) })), 'start');
</script>

<!-- on the way only the look button stays: the floors move into the step card -->
<div class="side">
  <span class="step" class:away={onWay} inert={onWay}><Button kind="glass" round label={t('map.maps')} onclick={maps}>{#snippet icon()}<Layers size={20} />{/snippet}</Button></span>
  <span class="step" class:away={onWay} inert={onWay}><FloorRail bind:knob {floors} {routeFloors} {cur} {kp} {dragging} {swipeable} {swiped} {onpick} /></span>
  <!-- a tap turns the map light or dark at once -->
  <Button kind="glass" round label={t('map.theme')} onclick={(e) => onflip(e.currentTarget as Element)}>
    {#snippet icon()}{#if look === 'dark'}<Moon size={20} />{:else}<Sun size={20} />{/if}{/snippet}</Button>
</div>
<!-- "free now": on the main map only (its rooms' numbers are where the tint goes); the 2023 plan as it was given, over
     our redraw of it, to compare -->
{#if free}
  <button class="sw glass glass-pill press" class:on={freeOn} class:away={onWay} use:glass onclick={ontogglefree} aria-pressed={freeOn}><i aria-hidden="true"></i>{t('map.freeNow')}</button>
{/if}
{#if ver === 'old'}
  <button class="sw glass glass-pill press" class:on={orig} use:glass onclick={() => { haptic.select(); orig = !orig; }} aria-pressed={orig}><i aria-hidden="true"></i>{t('map.orig')}</button>
{/if}

<style>
  .side { position: absolute; z-index: 2; left: 12px; right: 12px; top: calc(max(48px, var(--top)) + 10px); display: flex; align-items: center; justify-content: space-between; gap: var(--s-2); }
  .step { display: inline-flex; flex: none; transition: opacity var(--t-base), transform var(--t-slow) var(--ease-spring); }
  .away { opacity: 0; pointer-events: none; }
  .step.away { transform: translateY(-30px); }
  .sw { position: absolute; z-index: 1; left: 12px; top: calc(max(48px, var(--top)) + 62px); height: var(--ctl-s); padding: 0 var(--s-4) 0 var(--s-3); border-radius: var(--r-full);
    display: flex; align-items: center; gap: var(--s-2); font: var(--type-label); color: var(--text); transition: transform var(--t-spring) var(--ease-bounce), opacity var(--t-base); }
  /* off: a ring, on: filled; the colour is the tint's own on the plan */
  .sw i { width: 10px; height: 10px; border-radius: 50%; box-shadow: inset 0 0 0 2px var(--success); transition: background var(--t-fast); }
  .sw.on i { background: var(--success); }
</style>
