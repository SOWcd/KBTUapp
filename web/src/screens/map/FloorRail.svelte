<script lang="ts">
  // The campus map's floors: a glass capsule of six numbers and the tab bar's lens on the one shown. At the top of the
  // map it takes the map's gestures (floorSwipe.ts hands over the listeners, the lens's place `kp` and whether the last
  // touch was a drag); on the way it is the step card's last row (`wide`: a quiet fill there, glass on glass is never
  // drawn); in the header's row (`head`) the side pills' height and their type (one row of three alike), its floors
  // sharing the room between Telegram's buttons.
  // A dot marks the floors a route passes.
  import { t } from '../../lib/i18n/index.svelte';
  import { glass } from '../../ui/glass';
  import { floorName } from './mapFind';

  let { knob = $bindable(), floors, routeFloors, cur, kp, dragging = false, wide = false, head = false, swipeable, swiped, onpick }: {
    knob?: HTMLSpanElement; floors: number[]; routeFloors: Set<number>; cur: number; kp: number; dragging?: boolean; wide?: boolean; head?: boolean;
    swipeable?: (el: HTMLElement) => { destroy: () => void }; swiped?: () => boolean; onpick: (n: number) => void;
  } = $props();
  const swipe = (el: HTMLElement) => swipeable?.(el);
</script>

<div class="rail glass glass-pill" class:wide class:head class:dragging use:glass use:swipe role="group" aria-label={t('map.floors')} style:--kp={kp} style:--n={floors.length}>
  <span class="knob" bind:this={knob} aria-hidden="true"></span>
  <!-- all six always there: the 2023 plan's missing basement folds away in step with the lens, so the rail narrows
       instead of jumping -->
  {#each [0, 1, 2, 3, 4, 5] as n (n)}{@const gone = !floors.includes(n)}<button aria-pressed={cur === n} class:on={cur === n}
    class:r={routeFloors.has(n)} class:gone tabindex={gone ? -1 : undefined} aria-hidden={gone || undefined} onclick={() => { if (!swiped?.()) onpick(n); }}
    aria-label={floorName(n)}>{n || t('map.bShort')}</button>{/each}
</div>

<style>
  /* the lens's place: one registered number, so its spring is the browser's own */
  @property --kp { syntax: '<number>'; inherits: true; initial-value: 0; }
  /* a floor's button shrinks on a narrow phone so the top row fits (two 44 px buttons, two gaps, the sides) */
  .rail { --fb: min(42px, calc((100vw - 136px) / 6)); display: flex; padding: 3px; border-radius: var(--r-full); touch-action: none;
    transition: --kp var(--t-spring) var(--ease-spring); }
  .rail.dragging { transition: none; }
  .rail.wide { --fb: calc((100% - 6px) / 6); }
  .rail.head { --fb: min(36px, calc((100vw - 204px) / var(--n))); }
  .rail.head { padding: 2px; }
  .head .knob { left: 2px; top: 2px; bottom: 2px; }
  .head button { height: 30px; font: 600 var(--fs-body)/1 var(--font-text); font-variant-numeric: tabular-nums; }
  .head button::before { inset: -7px 0; }
  .knob { position: absolute; left: 3px; top: 3px; bottom: 3px; width: var(--fb); translate: calc(var(--kp) * 100%) 0; border-radius: var(--r-full); pointer-events: none;
    background: linear-gradient(var(--lens-top), transparent 70%), var(--lens); box-shadow: var(--lens-shadow); }
  .knob::after { content: ''; position: absolute; inset: 0; padding: 1px; border-radius: inherit;
    background: radial-gradient(ellipse 60% 150% at 24% 0%, var(--lens-rim), transparent 72%), radial-gradient(ellipse 50% 140% at 76% 100%, var(--lens-rim-low), transparent 72%);
    -webkit-mask: linear-gradient(black 0 0) content-box, linear-gradient(black 0 0); mask: linear-gradient(black 0 0) content-box, linear-gradient(black 0 0);
    -webkit-mask-composite: xor; mask-composite: exclude; }
  button { position: relative; width: var(--fb); height: 38px; border-radius: var(--r-full); display: grid; place-items: center; font: 700 var(--fs-card)/1 var(--font-display);
    color: var(--text-2); transition: color var(--t-base), width var(--t-slow) var(--ease-spring), opacity var(--t-base); }
  button::before { content: ''; position: absolute; inset: -3px 0; } /* 44 to the finger */
  .wide button { flex: 1; width: auto; }
  button.on { color: var(--text); }
  button.gone { width: 0; opacity: 0; overflow: hidden; pointer-events: none; }
  button.r::after { content: ''; position: absolute; bottom: 3px; left: calc(50% - 2.5px); width: 5px; height: 5px; border-radius: 50%; background: var(--accent-text); }
</style>
