<script lang="ts">
  // A pin (awards plan): a one-time award for a moment, an upright enamel shield in a polished gold frame, so it never
  // reads as a medal (round, levels) or a status (the seal by the name). The medals' craft (ui/Medallion) in another
  // shape, one inline SVG: the frame's chamfers, the enamel recessed in the event's own colour with the sunburst cut
  // and the iridescence in its depth, the event's emoji riding the tilt over it (base.css .z), the light on the glass
  // following it, the year small from 64 px. Gradients only, no filters, no image files.
  import Emoji from './Emoji.svelte';
  import { METALS } from './metals';
  let { color, emoji = '', year, off = false, hidden = false, size = 58 }:
    { color: string; emoji?: string; year?: number; off?: boolean; hidden?: boolean; size?: number } = $props();
  const id = $props.id(); // gradient ids per pin
  const m = METALS.g;
  const SHIELD = 'M100 78Q256 44 412 78Q440 84 440 112V268Q440 398 256 480Q72 398 72 268V112Q72 84 100 78Z'; // in a 512 box
  const fit = (k: number) => `translate(256 268) scale(${k}) translate(-256 -268)`; // the same outline, nested
</script>

<span class="pin" class:off style="width:{size}px;height:{size}px">
  <svg viewBox="0 0 512 512" aria-hidden="true">
    <defs>
      <linearGradient id="{id}r" x1="0.14" y1="0.04" x2="0.86" y2="0.96">{#each m.rim as c, i (i)}<stop offset={i / 5} stop-color={c} />{/each}</linearGradient>
      <linearGradient id="{id}v" x1="0.86" y1="0.96" x2="0.14" y2="0.04">{#each m.rim as c, i (i)}<stop offset={i / 5} stop-color={c} />{/each}</linearGradient>
      <!-- the enamel's own light and depth over the event's colour, whatever it is -->
      <radialGradient id="{id}w" cx="0.36" cy="0.26" r="0.6"><stop offset="0" stop-color="rgb(255, 255, 255)" stop-opacity="0.2" /><stop offset="1" stop-color="rgb(255, 255, 255)" stop-opacity="0" /></radialGradient>
      <radialGradient id="{id}k" cx="0.36" cy="0.28" r="0.85"><stop offset="0" stop-color="rgb(0, 0, 12)" stop-opacity="0.04" /><stop offset="0.55" stop-color="rgb(0, 0, 12)" stop-opacity="0.4" /><stop offset="1" stop-color="rgb(0, 0, 12)" stop-opacity="0.8" /></radialGradient>
      <radialGradient id="{id}i" cx="0.78" cy="0.84" r="0.6">
        <stop offset="0" stop-color="rgb(255, 150, 200)" stop-opacity="0.45" /><stop offset="0.38" stop-color="rgb(190, 110, 255)" stop-opacity="0.32" />
        <stop offset="0.72" stop-color="rgb(90, 150, 255)" stop-opacity="0.12" /><stop offset="1" stop-color="rgb(90, 200, 255)" stop-opacity="0" />
      </radialGradient>
      <linearGradient id="{id}n" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="rgb(0, 0, 0)" stop-opacity="0.6" /><stop offset="0.45" stop-color="rgb(0, 0, 0)" stop-opacity="0" /></linearGradient>
      <linearGradient id="{id}g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="rgb(255, 255, 255)" stop-opacity="0" /><stop offset="0.5" stop-color="rgb(255, 255, 255)" stop-opacity="0.3" /><stop offset="1" stop-color="rgb(255, 255, 255)" stop-opacity="0" /></linearGradient>
      <clipPath id="{id}c"><path d={SHIELD} transform={fit(0.8)} /></clipPath>
    </defs>
    <!-- the frame: a thin outer chamfer, the polished band, the chamfer falling into the field -->
    <path d={SHIELD} fill="url(#{id}v)" />
    <path d={SHIELD} transform={fit(0.965)} fill="url(#{id}r)" />
    <path d={SHIELD} transform={fit(0.86)} fill="url(#{id}v)" />
    <path d={SHIELD} transform={fit(0.994)} fill="none" stroke={m.deep} stroke-opacity="0.55" stroke-width="3" />
    <path d={SHIELD} transform={fit(0.812)} fill={m.deep} />
    <!-- the enamel, recessed: the event's colour, its depth, the sunburst, the frame's shadow along its top -->
    <g clip-path="url(#{id}c)">
      <rect width="512" height="512" fill={color} />
      <rect width="512" height="512" fill="url(#{id}k)" />
      <rect width="512" height="512" fill="url(#{id}w)" />
      <circle cx="256" cy="268" r="120" fill="none" stroke="rgb(255, 255, 255)" stroke-opacity="0.04" stroke-width="240" stroke-dasharray="3.1416 3.1416" />
      <rect width="512" height="512" fill="url(#{id}i)" />
      <path d={SHIELD} transform={fit(0.775)} fill="none" stroke="url(#{id}n)" stroke-width="20" />
      <g class="lt"><rect x="180" y="-150" width="150" height="820" transform="rotate(32 256 256)" fill="url(#{id}g)" fill-opacity="0.6" /></g>
    </g>
  </svg>
  {#if hidden}<span class="q" style:font-size="{Math.round(size * 0.4)}px">?</span>
  {:else}<span class="glyph z" style:--z={(size * 0.03).toFixed(1)}><Emoji name={emoji} size={Math.round(size * 0.4)} /></span>{/if}
  {#if year && size >= 64 && !hidden}<span class="yr num" style:font-size="{Math.max(8, Math.round(size * 0.075))}px">{year}</span>{/if}
</span>

<style>
  .pin { position: relative; flex: none; display: inline-flex; filter: drop-shadow(0 4px 6px rgba(0, 0, 0, 0.3)); }
  .pin > :global(*) { position: absolute; inset: 0; width: 100%; height: 100%; }
  .lt { transform: translate(calc(-90px + var(--gx, 0) * 180px), calc(var(--gy, 0) * 100px)); }
  :global(html.lowfx) .lt { transform: translate(-90px, 0); }
  @media (prefers-reduced-motion: reduce) { .lt { transform: translate(-90px, 0); } }
  .glyph { display: flex; align-items: center; justify-content: center; padding-bottom: 12%; } /* clear of the year */
  .q { display: flex; align-items: center; justify-content: center; padding-bottom: 6%; font-weight: 800; color: rgba(255, 255, 255, 0.7); }
  /* the year on the enamel above the point, in the frame's gold */
  .yr { top: auto; bottom: 21%; height: auto; text-align: center; font-weight: 800; letter-spacing: 0.06em; line-height: 1; color: rgb(255, 222, 130); }
  .off { filter: grayscale(1); opacity: 0.38; }
</style>
