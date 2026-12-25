<script module lang="ts">
  let n = 0; // a gradient's id is the page's: one per instance
</script>

<script lang="ts">
  // The assistant's mark in three looks to pick from (ui/KriIcon.svelte shows the one asked for; lib/ux.ts ?kri=1|2|3):
  //   1  the sphere of points: the figure that thinks on its screen (assistant/Sphere), held still
  //   2  the pearl: one ball of glass, lit from the upper left
  //   3  the K: its name's letter, a stem and a chevron drawn in the icons' own line
  // All three are still pictures: nothing runs while the button sits there. A press moves the mark once (a transform
  // on a transition), and not at all under power saving or "reduce motion".
  let { look, size = 24, strokeWidth = 2 }: { look: '1' | '2' | '3'; size?: number; strokeWidth?: number } = $props();
  const id = `kri-g${n++}`;
</script>

<svg class="k k{look}" width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
  {#if look === '1'}
    <!-- a Fibonacci sphere seen a little from above, the near points bigger and brighter; fewer of them when small -->
    {#if size < 18}
      <g class="m"><circle cx="10.04" cy="14.96" r="2.02" opacity="0.97"/><circle cx="13.06" cy="8.03" r="1.97" opacity="0.97"/><circle cx="18.18" cy="11.71" r="1.68" opacity="0.91"/><circle cx="6.03" cy="9.99" r="1.67" opacity="0.91"/><circle cx="15.46" cy="18.07" r="1.54" opacity="0.88"/><circle cx="14.34" cy="3.98" r="1.23" opacity="0.80"/><circle cx="7.64" cy="19.35" r="1.18" opacity="0.79"/><circle cx="7.62" cy="4.62" r="1.17" opacity="0.79"/><circle cx="3.46" cy="14.73" r="1.06" opacity="0.74"/><circle cx="21.09" cy="13.41" r="0.97" opacity="0.70"/><circle cx="19.69" cy="6.82" r="0.94" opacity="0.67"/><circle cx="12.09" cy="21.31" r="0.90" opacity="0.63"/><circle cx="3.11" cy="9.32" r="0.90" opacity="0.61"/></g>
    {:else}
      <g class="m"><circle cx="12.22" cy="13.50" r="1.56" opacity="1.00"/><circle cx="10.40" cy="8.67" r="1.47" opacity="0.98"/><circle cx="15.39" cy="10.42" r="1.47" opacity="0.98"/><circle cx="8.48" cy="15.75" r="1.37" opacity="0.95"/><circle cx="6.89" cy="11.19" r="1.37" opacity="0.95"/><circle cx="14.53" cy="17.29" r="1.31" opacity="0.94"/><circle cx="17.92" cy="14.33" r="1.25" opacity="0.92"/><circle cx="12.73" cy="5.11" r="1.19" opacity="0.91"/><circle cx="16.69" cy="6.82" r="1.19" opacity="0.90"/><circle cx="7.65" cy="5.95" r="1.13" opacity="0.89"/><circle cx="10.86" cy="19.38" r="1.13" opacity="0.89"/><circle cx="19.97" cy="10.82" r="1.04" opacity="0.86"/><circle cx="3.86" cy="12.80" r="1.03" opacity="0.86"/><circle cx="5.46" cy="17.15" r="1.01" opacity="0.85"/><circle cx="4.26" cy="8.04" r="0.95" opacity="0.83"/><circle cx="16.02" cy="20.02" r="0.90" opacity="0.81"/><circle cx="19.31" cy="17.27" r="0.89" opacity="0.80"/><circle cx="13.57" cy="2.95" r="0.86" opacity="0.79"/><circle cx="9.03" cy="3.20" r="0.84" opacity="0.78"/><circle cx="19.99" cy="7.21" r="0.84" opacity="0.78"/><circle cx="8.19" cy="20.56" r="0.83" opacity="0.77"/><circle cx="21.45" cy="13.85" r="0.77" opacity="0.75"/><circle cx="12.74" cy="21.69" r="0.75" opacity="0.73"/><circle cx="17.60" cy="3.97" r="0.74" opacity="0.72"/><circle cx="2.44" cy="9.27" r="0.70" opacity="0.69"/><circle cx="4.96" cy="4.97" r="0.70" opacity="0.69"/><circle cx="21.87" cy="10.23" r="0.67" opacity="0.66"/><circle cx="18.67" cy="19.50" r="0.66" opacity="0.64"/><circle cx="21.00" cy="16.37" r="0.65" opacity="0.60"/></g>
    {/if}
  {:else if look === '2'}
    <radialGradient {id} cx="0.32" cy="0.26" r="0.85"><stop class="a" offset="0" stop-color="currentColor"/><stop class="b" offset="0.5" stop-color="currentColor"/><stop class="c" offset="1" stop-color="currentColor"/></radialGradient>
    <circle class="m" cx="12" cy="12" r="8.5" fill="url(#{id})"/>
  {:else}
    <g fill="none" stroke="currentColor" stroke-width={strokeWidth * 1.1} stroke-linecap="round" stroke-linejoin="round"><path d="M7 4.5v15"/><path class="m" d="M17.5 5l-6.9 7 6.9 7"/></g>
  {/if}
</svg>

<style>
  .k { flex: none; overflow: visible; }
  .m { transform-box: fill-box; transform-origin: center; transition: transform var(--t-base) var(--ease-spring); }
  /* the pearl's light: on the night the lit side is the bright one, on the day the shaded side is the ink */
  .a { stop-opacity: 1; } .b { stop-opacity: 0.72; } .c { stop-opacity: 0.24; }
  :global(:is(:root[data-theme='light'], .theme-light)) .a { stop-opacity: 0.3; }
  :global(:is(:root[data-theme='light'], .theme-light)) .c { stop-opacity: 1; }
  /* pressed: the sphere turns a little, the pearl gives, the chevron closes on its stem */
  @media (prefers-reduced-motion: no-preference) {
    :global(html:not(.lowfx) button:active) .k1 .m { transform: rotate(40deg) scale(0.94); }
    :global(html:not(.lowfx) button:active) .k2 .m { transform: scale(0.86); }
    :global(html:not(.lowfx) button:active) .k3 .m { transform: translateX(-1.6px); }
  }
</style>
