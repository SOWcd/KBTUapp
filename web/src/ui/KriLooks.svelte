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
      <g class="m"><circle cx="10.15" cy="14.78" r="1.87" opacity="0.97"/><circle cx="13.00" cy="8.27" r="1.82" opacity="0.95"/><circle cx="17.82" cy="11.73" r="1.51" opacity="0.88"/><circle cx="6.38" cy="10.11" r="1.49" opacity="0.88"/><circle cx="15.25" cy="17.71" r="1.35" opacity="0.84"/><circle cx="14.21" cy="4.45" r="1.02" opacity="0.73"/><circle cx="7.90" cy="18.91" r="0.96" opacity="0.71"/><circle cx="7.88" cy="5.06" r="0.95" opacity="0.70"/><circle cx="3.97" cy="14.57" r="0.83" opacity="0.64"/><circle cx="20.56" cy="13.33" r="0.73" opacity="0.58"/><circle cx="19.23" cy="7.13" r="0.70" opacity="0.55"/><circle cx="17.39" cy="18.89" r="0.68" opacity="0.53"/><circle cx="12.08" cy="20.76" r="0.66" opacity="0.49"/><circle cx="3.63" cy="9.48" r="0.65" opacity="0.46"/></g>
    {:else}
      <g class="m"><circle cx="12.20" cy="13.39" r="1.30" opacity="0.99"/><circle cx="10.52" cy="8.91" r="1.22" opacity="0.97"/><circle cx="15.15" cy="10.54" r="1.21" opacity="0.97"/><circle cx="8.74" cy="15.48" r="1.12" opacity="0.93"/><circle cx="7.27" cy="11.25" r="1.12" opacity="0.93"/><circle cx="14.34" cy="16.90" r="1.06" opacity="0.91"/><circle cx="17.49" cy="14.16" r="1.01" opacity="0.89"/><circle cx="12.68" cy="5.61" r="0.95" opacity="0.87"/><circle cx="16.35" cy="7.20" r="0.94" opacity="0.87"/><circle cx="7.97" cy="6.39" r="0.88" opacity="0.84"/><circle cx="10.95" cy="18.84" r="0.88" opacity="0.84"/><circle cx="19.39" cy="10.90" r="0.80" opacity="0.81"/><circle cx="4.45" cy="12.74" r="0.79" opacity="0.80"/><circle cx="5.94" cy="16.77" r="0.76" opacity="0.79"/><circle cx="4.82" cy="8.33" r="0.71" opacity="0.76"/><circle cx="15.73" cy="19.43" r="0.66" opacity="0.74"/><circle cx="18.78" cy="16.89" r="0.66" opacity="0.73"/><circle cx="13.45" cy="3.60" r="0.62" opacity="0.71"/><circle cx="9.24" cy="3.84" r="0.61" opacity="0.70"/><circle cx="19.40" cy="7.56" r="0.60" opacity="0.70"/><circle cx="8.46" cy="19.94" r="0.59" opacity="0.69"/><circle cx="20.77" cy="13.71" r="0.54" opacity="0.65"/><circle cx="12.68" cy="20.98" r="0.52" opacity="0.63"/><circle cx="17.19" cy="4.56" r="0.51" opacity="0.62"/><circle cx="3.00" cy="13.62" r="0.49" opacity="0.60"/><circle cx="3.14" cy="9.47" r="0.47" opacity="0.58"/><circle cx="5.47" cy="5.48" r="0.47" opacity="0.57"/><circle cx="21.15" cy="10.36" r="0.44" opacity="0.53"/><circle cx="18.18" cy="18.96" r="0.43" opacity="0.51"/><circle cx="20.34" cy="16.06" r="0.42" opacity="0.45"/><circle cx="14.86" cy="20.82" r="0.42" opacity="0.45"/></g>
    {/if}
  {:else if look === '2'}
    <radialGradient {id} cx="0.36" cy="0.3" r="0.8"><stop class="a" offset="0" stop-color="currentColor"/><stop class="b" offset="0.55" stop-color="currentColor"/><stop class="c" offset="1" stop-color="currentColor"/></radialGradient>
    <circle class="m" cx="12" cy="12" r="8.5" fill="url(#{id})"/>
  {:else}
    <g fill="none" stroke="currentColor" stroke-width={strokeWidth * 1.1} stroke-linecap="round" stroke-linejoin="round"><path d="M7 4.5v15"/><path class="m" d="M17.5 5l-6.9 7 6.9 7"/></g>
  {/if}
</svg>

<style>
  .k { flex: none; overflow: visible; }
  .m { transform-box: fill-box; transform-origin: center; transition: transform var(--t-base) var(--ease-spring); }
  /* the pearl's light: on the night the lit side is the bright one, on the day the shaded side is the ink */
  .a { stop-opacity: 1; } .b { stop-opacity: 0.8; } .c { stop-opacity: 0.4; }
  :global(:is(:root[data-theme='light'], .theme-light)) .a { stop-opacity: 0.38; }
  :global(:is(:root[data-theme='light'], .theme-light)) .c { stop-opacity: 1; }
  /* pressed: the sphere turns a little, the pearl gives, the chevron closes on its stem */
  @media (prefers-reduced-motion: no-preference) {
    :global(html:not(.lowfx) button:active) .k1 .m { transform: rotate(40deg) scale(0.94); }
    :global(html:not(.lowfx) button:active) .k2 .m { transform: scale(0.86); }
    :global(html:not(.lowfx) button:active) .k3 .m { transform: translateX(-1.6px); }
  }
</style>
