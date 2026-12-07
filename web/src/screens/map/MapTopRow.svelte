<script lang="ts">
  // The campus map's top (CampusMap.svelte). The floors (FloorRail, .side) sit in the header's own row, between
  // Telegram's Back and its menu (or the web app's side pills), where our capsule stands on the other screens: no empty
  // strip under that row (owner, Dec 5). Under the menu, a column of round glass buttons: the light/dark switch and the
  // maps (the app's pull-down grows out of it); at the left the "free now" and "the 2023 plan as given" switches. The
  // camera rests the plan below .side (mapCamera.ts).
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
<div class="side step" class:away={onWay} inert={onWay}><FloorRail head bind:knob {floors} {routeFloors} {cur} {kp} {dragging} {swipeable} {swiped} {onpick} /></div>
<div class="tools">
  <!-- a tap turns the map light or dark at once -->
  <Button kind="glass" round label={t('map.theme')} onclick={(e) => onflip(e.currentTarget as Element)}>
    {#snippet icon()}{#if look === 'dark'}<Moon size={20} />{:else}<Sun size={20} />{/if}{/snippet}</Button>
  <span class="step" class:away={onWay} inert={onWay}><Button kind="glass" round label={t('map.maps')} onclick={maps}>{#snippet icon()}<Layers size={20} />{/snippet}</Button></span>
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
  /* the header's row: the capsule's place and height (ui/Capsule .cap), 99 px a side left to Telegram's buttons */
  .side { --row: max(8px, calc(var(--safe-top) + (var(--tg-head) - 38px) / 2)); position: absolute; z-index: 2; top: var(--row); left: 50%;
    translate: -50% 0; max-width: calc(100vw - 198px); display: flex; }
  .step { display: inline-flex; flex: none; transition: opacity var(--t-base), transform var(--t-slow) var(--ease-spring); }
  .away { opacity: 0; pointer-events: none; }
  .step.away { transform: translateY(-30px); }
  /* under the header's row: the look and the maps at the right, the switches at the left */
  .tools { position: absolute; z-index: 2; right: 12px; top: calc(max(8px, var(--safe-top) + (var(--tg-head) - 38px) / 2) + 38px + var(--s-3));
    display: flex; flex-direction: column; gap: var(--s-2); }
  .sw { position: absolute; z-index: 1; left: 12px; top: calc(max(8px, var(--safe-top) + (var(--tg-head) - 38px) / 2) + 38px + var(--s-3) + 4px); height: var(--ctl-s); padding: 0 var(--s-4) 0 var(--s-3); border-radius: var(--r-full);
    display: flex; align-items: center; gap: var(--s-2); font: var(--type-label); color: var(--text); transition: transform var(--t-spring) var(--ease-bounce), opacity var(--t-base); }
  /* off: a ring, on: filled; the colour is the tint's own on the plan */
  .sw i { width: 10px; height: 10px; border-radius: 50%; box-shadow: inset 0 0 0 2px var(--success); transition: background var(--t-fast); }
  .sw.on i { background: var(--success); }
</style>
