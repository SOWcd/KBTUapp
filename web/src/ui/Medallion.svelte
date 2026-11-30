<script lang="ts">
  // A medal (owner, Nov 30: drawn from zero, all of it vector; Season ticket was the pilot). One inline SVG, sharp at
  // any size, no image files: a polished bezel in the level's metal, a recessed enamel field cut with a sunburst, the
  // medal's own picture in relief over it (ui/emblems), the level in a cartouche at the foot. The iridescence stays
  // inside the enamel. Gradients only, no filters: a shelf of them costs nothing to paint.
  // Motion is transform and opacity alone: the picture and the light ride the tilt (base.css .z; --gx/--gy from the
  // glass above, still in a list), and at full size a rare glint crosses the face. None under power saving or
  // reduced motion.
  import { EMBLEMS, STAR } from './emblems';
  let { code, metal = 'g', mark = '', level = 1, size = 64, off = false }: {
    code: string;                  // whose picture (ui/emblems)
    metal?: 'b' | 's' | 'g' | 'l'; // bronze, silver, gold, legend
    mark?: string;                 // the cartouche: none, a Roman numeral, 'top' the last level's star
    level?: number;                // for a picture that grows with it (Recruiter)
    size?: number;
    off?: boolean;                 // not earned yet: no level, no glint (ui/Medal greys it)
  } = $props();
  const id = $props.id(); // gradient ids per medal

  // a metal: the bezel's reflection as six stops round the light, then its highlight, body, shade and deepest tone
  const METALS = {
    b: { rim: ['rgb(255, 226, 194)', 'rgb(216, 148, 98)', 'rgb(160, 92, 52)', 'rgb(84, 42, 20)', 'rgb(176, 106, 64)', 'rgb(236, 178, 130)'], hi: 'rgb(255, 232, 206)', body: 'rgb(210, 140, 92)', lo: 'rgb(136, 74, 40)', deep: 'rgb(56, 28, 12)' },
    s: { rim: ['rgb(255, 255, 255)', 'rgb(214, 222, 236)', 'rgb(150, 162, 184)', 'rgb(84, 94, 118)', 'rgb(168, 178, 198)', 'rgb(236, 240, 248)'], hi: 'rgb(255, 255, 255)', body: 'rgb(206, 214, 230)', lo: 'rgb(122, 134, 158)', deep: 'rgb(40, 48, 68)' },
    g: { rim: ['rgb(255, 246, 206)', 'rgb(246, 208, 108)', 'rgb(206, 154, 48)', 'rgb(126, 82, 14)', 'rgb(218, 168, 62)', 'rgb(252, 226, 144)'], hi: 'rgb(255, 247, 214)', body: 'rgb(240, 198, 96)', lo: 'rgb(168, 116, 28)', deep: 'rgb(74, 46, 6)' },
    // legend: anodised titanium, the one metal with colour of its own
    l: { rim: ['rgb(232, 240, 255)', 'rgb(124, 204, 240)', 'rgb(110, 98, 216)', 'rgb(36, 24, 84)', 'rgb(188, 106, 198)', 'rgb(250, 208, 172)'], hi: 'rgb(255, 255, 255)', body: 'rgb(206, 198, 248)', lo: 'rgb(112, 92, 200)', deep: 'rgb(26, 16, 66)' },
  };
  const m = $derived(METALS[metal]);
  const em = $derived.by(() => { const e = EMBLEMS[code] ?? EMBLEMS.regular; return typeof e === 'function' ? e(level) : e; });
  const inlay = $derived(em.e[3]);
  // a part may show only from a level, or only below one
  const layers = $derived(em.layers.map((l) => ({ ...l, p: l.p.filter((p) => level >= (p.lo ?? 0) && level < (p.hi ?? Infinity)) })));

  // the cartouche: a round plate for I and the star, a pill for a longer numeral; larger on a small medal, to stay
  // readable. The numeral is drawn, not set in a font: I a bar, V and X two strokes, a serif bar over and under it all
  const WIDE: Record<string, number> = { I: 3.8, V: 9.6, X: 9.6 };
  const GAP = 5.4;
  const num = $derived.by(() => {
    const cs = mark === 'top' ? [] : [...mark].filter((c) => c in WIDE);
    const span = cs.reduce((n, c) => n + WIDE[c], 0) + Math.max(0, cs.length - 1) * GAP;
    let x = -span / 2;
    return { span, glyphs: cs.map((c) => { const g = { c, x: x + WIDE[c] / 2 }; x += WIDE[c] + GAP; return g; }) };
  });
  const plate = $derived(Math.max(30, Math.ceil(num.span + 26.2)));

  // the rare glint at full size: a band of light crossing the face every 4-8 s (WAAPI: transform and opacity)
  let glint = $state<SVGGElement>();
  $effect(() => {
    const el = glint;
    if (!el || document.documentElement.classList.contains('lowfx') || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    let timer = 0;
    const next = () => (timer = window.setTimeout(() => {
      el.animate([{ transform: 'translate(-150px, -40px)', opacity: 0 }, { opacity: 1, offset: 0.3 }, { opacity: 1, offset: 0.7 }, { transform: 'translate(150px, 40px)', opacity: 0 }],
        { duration: 1200, easing: 'cubic-bezier(.45, 0, .3, 1)' });
      next();
    }, 4000 + Math.random() * 4000));
    next();
    return () => clearTimeout(timer);
  });
</script>

{#snippet stops()}
  {#each m.rim as c, i (i)}<stop offset={i / 5} stop-color={c} />{/each}
{/snippet}

<svg class="md" width={size} height={size} viewBox="0 0 200 200" aria-hidden="true">
  <defs>
    <linearGradient id="{id}r" x1="0.14" y1="0.04" x2="0.86" y2="0.96">{@render stops()}</linearGradient>
    <linearGradient id="{id}v" x1="0.86" y1="0.96" x2="0.14" y2="0.04">{@render stops()}</linearGradient>
    <radialGradient id="{id}f" cx="0.36" cy="0.28" r="0.82"><stop offset="0" stop-color={em.e[0]} /><stop offset="0.55" stop-color={em.e[1]} /><stop offset="1" stop-color={em.e[2]} /></radialGradient>
    <linearGradient id="{id}n" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="rgb(0, 0, 0)" stop-opacity="0.6" /><stop offset="0.45" stop-color="rgb(0, 0, 0)" stop-opacity="0" /></linearGradient>
    <radialGradient id="{id}i" cx="0.8" cy="0.88" r="0.62">
      <stop offset="0" stop-color="rgb(255, 150, 200)" stop-opacity="0.5" /><stop offset="0.38" stop-color="rgb(190, 110, 255)" stop-opacity="0.36" />
      <stop offset="0.72" stop-color="rgb(90, 150, 255)" stop-opacity="0.14" /><stop offset="1" stop-color="rgb(90, 200, 255)" stop-opacity="0" />
    </radialGradient>
    <radialGradient id="{id}d" cx="0.34" cy="0.2" r="0.62"><stop offset="0" stop-color="rgb(255, 255, 255)" stop-opacity="0.16" /><stop offset="1" stop-color="rgb(255, 255, 255)" stop-opacity="0" /></radialGradient>
    <linearGradient id="{id}t" x1="0.1" y1="0" x2="0.5" y2="1"><stop offset="0" stop-color={m.hi} /><stop offset="0.5" stop-color={m.body} /><stop offset="1" stop-color={m.lo} /></linearGradient>
    <linearGradient id="{id}u" x1="0" y1="0" x2="0.4" y2="1"><stop offset="0" stop-color={m.lo} /><stop offset="1" stop-color={m.deep} /></linearGradient>
    <linearGradient id="{id}e" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="rgb(255, 255, 255)" stop-opacity="0.95" /><stop offset="0.6" stop-color="rgb(255, 255, 255)" stop-opacity="0" /></linearGradient>
    <linearGradient id="{id}g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="rgb(255, 255, 255)" stop-opacity="0" /><stop offset="0.5" stop-color="rgb(255, 255, 255)" stop-opacity="0.3" /><stop offset="1" stop-color="rgb(255, 255, 255)" stop-opacity="0" /></linearGradient>
    <clipPath id="{id}c"><circle cx="100" cy="100" r="84" /></clipPath>
    <clipPath id="{id}a"><circle cx="100" cy="100" r="100" /></clipPath>
  </defs>

  <!-- the bezel: a thin outer chamfer, the polished band, the chamfer falling into the field -->
  <circle cx="100" cy="100" r="100" fill="url(#{id}v)" />
  <circle cx="100" cy="100" r="97" fill="url(#{id}r)" />
  <circle cx="100" cy="100" r="89" fill="url(#{id}v)" />
  <circle cx="100" cy="100" r="99.4" fill="none" stroke={m.deep} stroke-opacity="0.55" stroke-width="1.2" />

  <!-- the enamel, recessed: its sunburst, the bezel's shadow along its top, the colour that lives in its depth -->
  <circle cx="100" cy="100" r="85" fill={m.deep} />
  <circle cx="100" cy="100" r="84" fill="url(#{id}f)" />
  <g clip-path="url(#{id}c)">
    <circle cx="100" cy="100" r="42" fill="none" stroke="rgb(255, 255, 255)" stroke-opacity="0.035" stroke-width="84" stroke-dasharray="1.0996 1.0996" />
    <circle cx="100" cy="100" r="84" fill="url(#{id}i)" />
    <circle cx="100" cy="100" r="80.5" fill="none" stroke="url(#{id}n)" stroke-width="7" />

    <!-- the picture: its far parts in shade, its near ones struck bright, enamel laid into them; each layer at its depth -->
    <g transform="translate(100 97)">
      {#each layers as l, i (i)}
        <g class="z" style:--z={l.z}><g transform={l.t}>
          {#each l.p as p, j (j)}
            {#if p.k === 'f'}
              <g transform={p.t}>
                <path d={p.d} transform="translate(2 5)" fill="rgb(0, 0, 0)" fill-opacity="0.3" />
                <path d={p.d} fill="url(#{id}u)" stroke={m.hi} stroke-opacity="0.4" stroke-width="1.2" />
              </g>
            {:else if p.k === 'n'}
              <g transform={p.t}>
                <path d={p.d} transform="translate(3 7)" fill="rgb(0, 0, 0)" fill-opacity="0.36" />
                <path d={p.d} transform="translate(0.6 2.8)" fill={m.deep} />
                <path d={p.d} fill="url(#{id}t)" />
                <path d={p.d} fill="none" stroke="url(#{id}e)" stroke-width="1.5" />
              </g>
            {:else if p.k === 'i' || p.k === 'a'}
              {@const ink = p.k === 'a' ? em.e[4] : inlay}
              <g transform={p.t} stroke-width="2" stroke-linejoin="round">
                <path d={p.d} transform="translate(0.9 1.2)" fill={m.hi} stroke={m.hi} />
                <path d={p.d} fill={ink} stroke={ink} />
              </g>
            {:else if p.k === 'c'}
              <path d={p.d} fill="none" stroke={m.deep} stroke-opacity="0.75" stroke-width={p.w} stroke-linecap="round" stroke-linejoin="round" stroke-dasharray={p.dash} />
            {:else}
              <g fill="none" stroke-width={p.w} stroke-linecap="round" stroke-linejoin="round">
                <path d={p.d} transform={p.k === 's' ? 'translate(3 7)' : 'translate(2 5)'} stroke="rgb(0, 0, 0)" stroke-opacity="0.32" />
                {#if p.k === 's'}<path d={p.d} transform="translate(0.6 2.8)" stroke={m.deep} />{/if}
                <path d={p.d} stroke="url(#{id}{p.k === 's' ? 't' : 'u'})" />
              </g>
            {/if}
          {/each}
        </g></g>
      {/each}
    </g>
    <!-- the enamel's glass over it all -->
    <circle cx="100" cy="100" r="84" fill="url(#{id}d)" />
  </g>

  <!-- the light on the enamel's glass: where it stands follows the tilt; the rare glint crosses the whole face -->
  <g clip-path="url(#{id}c)"><g class="lt"><rect x="70" y="-60" width="60" height="320" transform="rotate(32 100 100)" fill="url(#{id}g)" fill-opacity="0.6" /></g></g>
  {#if size >= 160 && !off}
    <g clip-path="url(#{id}a)">
      <g class="gl" bind:this={glint}><rect x="78" y="-60" width="44" height="320" transform="rotate(32 100 100)" fill="url(#{id}g)" /></g>
    </g>
  {/if}

  {#if mark && !off}
    <!-- the level, on its own plate over the bezel's foot -->
    <g transform="translate(100 {size < 80 ? 170 : 174}) scale({size < 80 ? 1.3 : 1})">
      <rect x={-plate / 2} y="-12" width={plate} height="30" rx="15" fill="rgb(0, 0, 0)" fill-opacity="0.4" />
      <rect x={-plate / 2} y="-15" width={plate} height="30" rx="15" fill="url(#{id}r)" />
      <rect x={-plate / 2 + 0.5} y="-14.5" width={plate - 1} height="29" rx="14.5" fill="none" stroke={m.deep} stroke-opacity="0.6" />
      <rect x={-plate / 2 + 3.4} y="-11.6" width={plate - 6.8} height="23.2" rx="11.6" fill={inlay} />
      {#if mark === 'top'}
        <path d={STAR} transform="scale(0.6)" fill={m.hi} stroke={m.hi} stroke-width="2" stroke-linejoin="round" />
      {:else}
        {#each num.glyphs as g, i (i)}
          {#if g.c === 'I'}<rect x={g.x - 1.9} y="-6.5" width="3.8" height="13" fill={m.hi} />
          {:else}<path d={g.c === 'V' ? 'M-3.3-6.5L0 4.6L3.3-6.5' : 'M-3.3-6.5L3.3 6.5M3.3-6.5L-3.3 6.5'} transform="translate({g.x} 0)" fill="none" stroke={m.hi} stroke-width="3" />{/if}
        {/each}
        <rect x={-num.span / 2 - 2.1} y="-7.4" width={num.span + 4.2} height="2.4" fill={m.hi} />
        <rect x={-num.span / 2 - 2.1} y="5" width={num.span + 4.2} height="2.4" fill={m.hi} />
      {/if}
    </g>
  {/if}
</svg>

<style>
  .md { display: block; flex: none; }
  .lt { transform: translate(calc(-34px + var(--gx, 0) * 70px), calc(var(--gy, 0) * 40px)); }
  .gl { opacity: 0; }
  /* a group inside an SVG is no layer of its own: a transition would repaint the face every frame of it, and glass.ts
     smooths the tilt already */
  .md :global(.z) { transition: none; will-change: auto; }
  :global(html.lowfx) .lt { transform: translate(-34px, 0); }
  @media (prefers-reduced-motion: reduce) { .lt { transform: translate(-34px, 0); } }
</style>
