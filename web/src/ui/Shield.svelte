<script lang="ts">
  // The app's staff seal by the name (Hero only: never in rows or lists): a shield in the awards' craft (ui/Medallion):
  // a polished frame with its chamfers, enamel recessed in it, a five-point star struck in the frame's metal.
  // 'moderator': silver on steel-blue enamel; 'admin': gold on enamel dark as ink. A tap by the name opens what it is
  // (AwardSheet). One inline SVG, gradients only, no filters.
  // `deep` (the award sheet): the star and the light on the glass ride the tilt glass.ts writes on an ancestor
  // (--gx/--gy, -1..1). Still under power saving and reduced motion. The small seal by the name stays still.
  import { METALS } from './metals';
  let { size = 16, role, deep = false }: { size?: number; role: 'admin' | 'moderator'; deep?: boolean } = $props();
  const m = $derived(METALS[role === 'admin' ? 'g' : 's']);
  // the enamel: its light, body and depth
  const enamel = $derived(role === 'admin' ? ['rgb(92, 66, 22)', 'rgb(36, 24, 8)', 'rgb(8, 5, 2)'] : ['rgb(58, 108, 176)', 'rgb(22, 48, 92)', 'rgb(5, 12, 28)']);
  const id = $props.id(); // gradient ids per seal
  const SHIELD = 'M16 1.6 27.6 5.4V14.2C27.6 21.8 22.6 27.4 16 30.4 9.4 27.4 4.4 21.8 4.4 14.2V5.4Z'; // in a 32 box
  // a star, not a check: a check reads as "verified account"
  const STAR = 'M16 8.6 17.7 13.25 22.66 13.44 18.76 16.5 20.11 21.26 16 18.5 11.89 21.26 13.24 16.5 9.34 13.44 14.3 13.25Z';
  const fit = (k: number) => `translate(16 16) scale(${k}) translate(-16 -16)`; // the same outline, nested
</script>

<svg class="seal" class:deep width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
  <defs>
    <linearGradient id="{id}r" x1="0.14" y1="0.04" x2="0.86" y2="0.96">{#each m.rim as c, i (i)}<stop offset={i / 5} stop-color={c} />{/each}</linearGradient>
    <linearGradient id="{id}v" x1="0.86" y1="0.96" x2="0.14" y2="0.04">{#each m.rim as c, i (i)}<stop offset={i / 5} stop-color={c} />{/each}</linearGradient>
    <radialGradient id="{id}f" cx="0.36" cy="0.24" r="0.85"><stop offset="0" stop-color={enamel[0]} /><stop offset="0.55" stop-color={enamel[1]} /><stop offset="1" stop-color={enamel[2]} /></radialGradient>
    <radialGradient id="{id}i" cx="0.8" cy="0.84" r="0.6">
      <stop offset="0" stop-color="rgb(255, 150, 200)" stop-opacity="0.45" /><stop offset="0.38" stop-color="rgb(190, 110, 255)" stop-opacity="0.32" />
      <stop offset="0.72" stop-color="rgb(90, 150, 255)" stop-opacity="0.12" /><stop offset="1" stop-color="rgb(90, 200, 255)" stop-opacity="0" />
    </radialGradient>
    <linearGradient id="{id}n" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="rgb(0, 0, 0)" stop-opacity="0.6" /><stop offset="0.45" stop-color="rgb(0, 0, 0)" stop-opacity="0" /></linearGradient>
    <linearGradient id="{id}t" x1="0.1" y1="0" x2="0.5" y2="1"><stop offset="0" stop-color={m.hi} /><stop offset="0.5" stop-color={m.body} /><stop offset="1" stop-color={m.lo} /></linearGradient>
    <linearGradient id="{id}e" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="rgb(255, 255, 255)" stop-opacity="0.95" /><stop offset="0.6" stop-color="rgb(255, 255, 255)" stop-opacity="0" /></linearGradient>
    <linearGradient id="{id}g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="rgb(255, 255, 255)" stop-opacity="0" /><stop offset="0.5" stop-color="rgb(255, 255, 255)" stop-opacity="0.3" /><stop offset="1" stop-color="rgb(255, 255, 255)" stop-opacity="0" /></linearGradient>
    <clipPath id="{id}c"><path d={SHIELD} transform={fit(0.76)} /></clipPath>
  </defs>
  <!-- the frame: a thin outer chamfer, the polished band, the chamfer falling into the field -->
  <path d={SHIELD} fill="url(#{id}v)" />
  <path d={SHIELD} transform={fit(0.96)} fill="url(#{id}r)" />
  <path d={SHIELD} transform={fit(0.83)} fill="url(#{id}v)" />
  <path d={SHIELD} transform={fit(0.775)} fill={m.deep} />
  <!-- the enamel, recessed: its sunburst, the colour in its depth, the frame's shadow along its top -->
  <g clip-path="url(#{id}c)">
    <rect width="32" height="32" fill="url(#{id}f)" />
    <circle cx="16" cy="16" r="7" fill="none" stroke="rgb(255, 255, 255)" stroke-opacity="0.04" stroke-width="14" stroke-dasharray="0.3665 0.3665" />
    <rect width="32" height="32" fill="url(#{id}i)" />
    <path d={SHIELD} transform={fit(0.735)} fill="none" stroke="url(#{id}n)" stroke-width="1.3" />
    <!-- the star, struck: its shadow, its edge, its face, the light along its top -->
    <g class="star">
      <path d={STAR} transform="translate(0.45 1)" fill="rgb(0, 0, 0)" fill-opacity="0.4" />
      <path d={STAR} transform="translate(0.1 0.4)" fill={m.deep} />
      <path d={STAR} fill="url(#{id}t)" />
      <path d={STAR} fill="none" stroke="url(#{id}e)" stroke-width="0.22" stroke-linejoin="round" />
    </g>
    <!-- the light on the enamel's glass -->
    <g class="lt"><rect x="11" y="-10" width="10" height="52" transform="rotate(32 16 16)" fill="url(#{id}g)" fill-opacity="0.6" /></g>
  </g>
</svg>

<style>
  .seal { flex: none; filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.35)); }
  .lt { transform: translateX(-5px); }
  /* in the viewBox's units (32 across): a unit is ~7 px on the sheet's 220 px shield */
  .deep .star { transform: translate(calc(var(--gx, 0) * -0.9px), calc(var(--gy, 0) * -0.55px)); }
  .deep .lt { transform: translate(calc(-5px + var(--gx, 0) * 10px), calc(var(--gy, 0) * 6px)); }
  /* still: the layers rest where a level phone puts them (power saving freezes the gyro, reduced motion never starts it) */
  :global(html.lowfx) .deep { --gx: 0; --gy: 0; }
  @media (prefers-reduced-motion: reduce) { .deep { --gx: 0; --gy: 0; } }
</style>
