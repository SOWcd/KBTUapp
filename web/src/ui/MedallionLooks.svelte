<script lang="ts">
  // Review only (?badges=a|b|c, ui/Medal; its own chunk, never loaded without the parameter): the medals in three looks
  // the owner picks from. Each draws the same pictures (ui/emblems) and the same levels as ui/Medallion, so a medal
  // added there is in the set at once.
  //   a  glass: a lens of black glass, a thick clear rim bright where it faces the light, the picture frosted white
  //      inside it; the level's metal only as a hair ring, the numeral's plate and the picture's one accent
  //   b  struck: one piece of the level's metal, the picture in relief, a beaded border; no enamel, no second colour
  //   c  particles: black stone, the picture made of points of light among dust; the level's metal as a thin ring
  // Gradients and one pattern, no filters. Motion as ui/Medallion: the tilt, and at full size a rare glint.
  // The one picked moves into ui/Medallion and this file goes.
  import { EMBLEMS, STAR } from './emblems';
  import { METALS, type Metal } from './metals';
  let { look, code, metal = 'g', mark = '', level = 1, size = 64, off = false }: {
    look: string; code: string; metal?: Metal; mark?: string; level?: number; size?: number; off?: boolean;
  } = $props();
  const id = $props.id();

  const m = $derived(METALS[metal]);
  const em = $derived(EMBLEMS[code] ?? EMBLEMS.regular);
  const layers = $derived(em.layers.map((l) => ({ ...l, p: l.p.filter((p) => level >= (p.lo ?? 0) && level < (p.hi ?? Infinity)) })));
  const small = $derived(size < 80);
  const W = 'rgb(255, 255, 255)', K = 'rgb(7, 7, 10)';

  // the numeral (ui/Medallion's): drawn, not set in a font
  const WIDE: Record<string, number> = { I: 3.8, V: 9.6, X: 9.6 };
  const num = $derived.by(() => {
    const cs = mark === 'top' ? [] : [...mark].filter((c) => c in WIDE);
    let x = 0;
    const at = cs.map((c, i) => { if (i) x += (cs[i - 1] + c).includes('V') ? 3.4 : 5.4; const g = { c, x: x + WIDE[c] / 2 }; x += WIDE[c]; return g; });
    return { span: x, glyphs: at.map((g) => ({ ...g, x: g.x - x / 2 })) };
  });
  const plate = $derived(Math.max(30, Math.ceil(num.span + 26.2)));

  // c: the dust, the same for a medal every time (seeded by its code); fewer and larger on a small one
  const dust = $derived.by(() => {
    let s = [...code].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7) || 1;
    const rnd = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
    return Array.from({ length: small ? 14 : 64 }, () => {
      const a = rnd() * 6.2832, r = 20 + Math.sqrt(rnd()) * 62;
      return { x: 100 + Math.cos(a) * r, y: 100 + Math.sin(a) * r, r: (0.5 + rnd() * 1.1) * (small ? 2.2 : 1), o: 0.18 + rnd() * 0.6 };
    });
  });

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

<svg class="mdl" width={size} height={size} viewBox="0 0 200 200" aria-hidden="true">
  <defs>
    <linearGradient id="{id}r" x1="0.14" y1="0.04" x2="0.86" y2="0.96">{@render stops()}</linearGradient>
    <linearGradient id="{id}v" x1="0.86" y1="0.96" x2="0.14" y2="0.04">{@render stops()}</linearGradient>
    <linearGradient id="{id}t" x1="0.1" y1="0" x2="0.5" y2="1"><stop offset="0" stop-color={m.hi} /><stop offset="0.5" stop-color={m.body} /><stop offset="1" stop-color={m.lo} /></linearGradient>
    <linearGradient id="{id}e" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color={W} stop-opacity="0.95" /><stop offset="0.6" stop-color={W} stop-opacity="0" /></linearGradient>
    <linearGradient id="{id}g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color={W} stop-opacity="0" /><stop offset="0.5" stop-color={W} stop-opacity="0.3" /><stop offset="1" stop-color={W} stop-opacity="0" /></linearGradient>
    <clipPath id="{id}c"><circle cx="100" cy="100" r="86" /></clipPath>
    <clipPath id="{id}a"><circle cx="100" cy="100" r="100" /></clipPath>
    {#if look === 'a'}
      <radialGradient id="{id}b" cx="0.34" cy="0.22" r="0.95"><stop offset="0" stop-color="rgb(64, 66, 76)" /><stop offset="0.45" stop-color="rgb(22, 23, 28)" /><stop offset="1" stop-color="rgb(3, 3, 5)" /></radialGradient>
      <linearGradient id="{id}k" x1="0.16" y1="0.04" x2="0.84" y2="0.96"><stop offset="0" stop-color={W} /><stop offset="0.3" stop-color={W} stop-opacity="0.3" /><stop offset="0.6" stop-color={W} stop-opacity="0.06" /><stop offset="1" stop-color={W} stop-opacity="0.55" /></linearGradient>
      <linearGradient id="{id}q" x1="0.84" y1="0.96" x2="0.16" y2="0.04"><stop offset="0" stop-color={W} stop-opacity="0.85" /><stop offset="0.4" stop-color={W} stop-opacity="0.08" /><stop offset="1" stop-color={W} stop-opacity="0.3" /></linearGradient>
      <linearGradient id="{id}w" x1="0.2" y1="0" x2="0.7" y2="1"><stop offset="0" stop-color={W} /><stop offset="1" stop-color="rgb(178, 184, 198)" /></linearGradient>
      <linearGradient id="{id}h" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color={W} stop-opacity="0.3" /><stop offset="1" stop-color={W} stop-opacity="0" /></linearGradient>
      <radialGradient id="{id}i" cx="0.8" cy="0.88" r="0.62">
        <stop offset="0" stop-color="rgb(255, 150, 200)" stop-opacity="0.34" /><stop offset="0.38" stop-color="rgb(190, 110, 255)" stop-opacity="0.24" />
        <stop offset="0.72" stop-color="rgb(90, 150, 255)" stop-opacity="0.1" /><stop offset="1" stop-color="rgb(90, 200, 255)" stop-opacity="0" />
      </radialGradient>
    {:else if look === 'b'}
      <radialGradient id="{id}f" cx="0.36" cy="0.28" r="0.86"><stop offset="0" stop-color={m.lo} /><stop offset="1" stop-color={m.deep} /></radialGradient>
      <linearGradient id="{id}n" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="rgb(0, 0, 0)" stop-opacity="0.55" /><stop offset="0.45" stop-color="rgb(0, 0, 0)" stop-opacity="0" /></linearGradient>
    {:else}
      <radialGradient id="{id}b" cx="0.4" cy="0.3" r="0.9"><stop offset="0" stop-color="rgb(26, 27, 33)" /><stop offset="0.6" stop-color="rgb(9, 9, 12)" /><stop offset="1" stop-color="rgb(0, 0, 0)" /></radialGradient>
      <pattern id="{id}p" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(28)"><circle cx="1" cy="1" r="1.05" fill={W} /><circle cx="3" cy="3" r="1.05" fill={W} /></pattern>
    {/if}
  </defs>

  <!-- the body -->
  {#if look === 'a'}
    <circle cx="100" cy="100" r="100" fill="url(#{id}b)" />
    <circle cx="100" cy="100" r="86" fill="url(#{id}i)" />
  {:else if look === 'b'}
    <circle cx="100" cy="100" r="100" fill="url(#{id}v)" />
    <circle cx="100" cy="100" r="97" fill="url(#{id}r)" />
    <circle cx="100" cy="100" r="89" fill="url(#{id}v)" />
    <circle cx="100" cy="100" r="99.4" fill="none" stroke={m.deep} stroke-opacity="0.55" stroke-width="1.2" />
    <circle cx="100" cy="100" r="86" fill="url(#{id}f)" />
    <circle cx="100" cy="100" r="43" fill="none" stroke={m.hi} stroke-opacity="0.05" stroke-width="86" stroke-dasharray="1.1257 1.1257" />
    <circle cx="100" cy="100" r="82.5" fill="none" stroke="url(#{id}n)" stroke-width="7" />
    {#if !small}<circle cx="100" cy="100" r="79" fill="none" stroke={m.body} stroke-width="2.6" stroke-linecap="round" stroke-dasharray="0.01 6.204" />{/if}
  {:else}
    <circle cx="100" cy="100" r="100" fill="url(#{id}b)" />
    <g class="z" style:--z={1.5}>{#each dust as d, i (i)}<circle cx={d.x} cy={d.y} r={d.r} fill={W} fill-opacity={d.o} />{/each}</g>
  {/if}

  <!-- the picture -->
  <g clip-path="url(#{id}c)"><g transform="translate(100 97)">
    {#each layers as l, i (i)}
      <g class="z" style:--z={l.z}><g transform={l.t}>
        {#each l.p as p, j (j)}
          {@const line = p.k === 'c' || p.k === 's' || p.k === 'l'}
          <g transform={p.t} fill="none" stroke-linecap="round" stroke-linejoin="round">
            {#if look === 'a'}
              {#if p.k === 'n'}
                <path d={p.d} transform="translate(2 6)" fill="rgb(0, 0, 0)" fill-opacity="0.5" />
                <path d={p.d} fill="url(#{id}w)" /><path d={p.d} stroke="url(#{id}e)" stroke-width="1.4" />
              {:else if p.k === 'f'}<path d={p.d} fill={W} fill-opacity="0.2" stroke={W} stroke-opacity="0.5" stroke-width="1.2" />
              {:else if p.k === 'i'}<path d={p.d} fill="rgb(14, 15, 19)" />
              {:else if p.k === 'a'}<path d={p.d} fill="url(#{id}t)" stroke={m.hi} stroke-width="1" />
              {:else if p.k === 'c'}<path d={p.d} stroke="rgb(14, 15, 19)" stroke-opacity="0.8" stroke-width={p.w} stroke-dasharray={p.dash} />
              {:else if p.k === 's'}<path d={p.d} transform="translate(2 6)" stroke="rgb(0, 0, 0)" stroke-opacity="0.5" stroke-width={p.w} /><path d={p.d} stroke="url(#{id}w)" stroke-width={p.w} />
              {:else}<path d={p.d} stroke={W} stroke-opacity="0.42" stroke-width={p.w} />{/if}
            {:else if look === 'b'}
              {#if p.k === 'n'}
                <path d={p.d} transform="translate(3 7)" fill="rgb(0, 0, 0)" fill-opacity="0.4" /><path d={p.d} transform="translate(0.6 2.8)" fill={m.deep} />
                <path d={p.d} fill="url(#{id}t)" /><path d={p.d} stroke="url(#{id}e)" stroke-width="1.5" />
              {:else if p.k === 'f'}
                <path d={p.d} transform="translate(2 5)" fill="rgb(0, 0, 0)" fill-opacity="0.3" />
                <path d={p.d} fill={m.lo} stroke={m.hi} stroke-opacity="0.45" stroke-width="1.2" />
              {:else if p.k === 'i'}<path d={p.d} transform="translate(0.9 1.4)" fill={m.hi} /><path d={p.d} fill={m.deep} />
              {:else if p.k === 'a'}<path d={p.d} transform="translate(0.6 1.6)" fill={m.deep} /><path d={p.d} fill={m.hi} />
              {:else if p.k === 'c'}<path d={p.d} stroke={m.deep} stroke-opacity="0.75" stroke-width={p.w} stroke-dasharray={p.dash} />
              {:else if p.k === 's'}
                <path d={p.d} transform="translate(3 7)" stroke="rgb(0, 0, 0)" stroke-opacity="0.34" stroke-width={p.w} /><path d={p.d} transform="translate(0.6 2.8)" stroke={m.deep} stroke-width={p.w} />
                <path d={p.d} stroke="url(#{id}t)" stroke-width={p.w} />
              {:else}<path d={p.d} stroke={m.body} stroke-opacity="0.7" stroke-width={p.w} />{/if}
            {:else if small}
              <!-- too small for points: the same picture in plain light -->
              {#if line}<path d={p.d} stroke={p.k === 'c' ? K : W} stroke-opacity={p.k === 'l' ? 0.45 : 1} stroke-width={p.w} stroke-dasharray={p.dash} />
              {:else}<path d={p.d} fill={p.k === 'i' ? K : p.k === 'a' ? m.body : W} fill-opacity={p.k === 'f' ? 0.36 : p.k === 'n' ? 0.94 : 1} />{/if}
            {:else if p.k === 'n'}
              <path d={p.d} fill="rgb(34, 35, 42)" stroke={K} stroke-width="5" /><path d={p.d} fill="url(#{id}p)" />
              <path d={p.d} stroke={W} stroke-width="2.3" stroke-dasharray="0.01 3.1" />
            {:else if p.k === 'f'}<path d={p.d} fill="url(#{id}p)" fill-opacity="0.3" stroke={W} stroke-opacity="0.55" stroke-width="1.5" stroke-dasharray="0.01 3.7" />
            {:else if p.k === 'i'}<path d={p.d} fill={K} stroke={K} stroke-width="1.5" />
            {:else if p.k === 'a'}<path d={p.d} fill="url(#{id}t)" stroke={K} stroke-width="1.5" />
            {:else if p.k === 'c'}<path d={p.d} stroke={K} stroke-width={(p.w ?? 2) + 0.8} stroke-dasharray={p.dash} />
            {:else}<path d={p.d} stroke={W} stroke-opacity={p.k === 's' ? 1 : 0.5} stroke-width={p.k === 's' ? (p.w ?? 6) * 0.5 : 1.6} stroke-dasharray="0.01 {p.k === 's' ? (p.w ?? 6) * 0.82 : 4}" />{/if}
          </g>
        {/each}
      </g></g>
    {/each}
  </g></g>

  <!-- the edge, over the picture -->
  {#if look === 'a'}
    <g clip-path="url(#{id}c)"><ellipse cx="100" cy="34" rx="78" ry="46" fill="url(#{id}h)" /></g>
    <circle cx="100" cy="100" r="95" fill="none" stroke="url(#{id}k)" stroke-opacity={small ? 0.8 : 0.42} stroke-width="10" />
    <circle cx="100" cy="100" r="98.8" fill="none" stroke="url(#{id}k)" stroke-width="2.4" />
    <circle cx="100" cy="100" r="91.4" fill="none" stroke="url(#{id}q)" stroke-width="1.8" />
    <circle cx="100" cy="100" r="88.4" fill="none" stroke="url(#{id}r)" stroke-width="2.4" />
  {:else if look === 'c'}
    <circle cx="100" cy="100" r="97.6" fill="none" stroke="url(#{id}r)" stroke-width={small ? 4.8 : 2.4} />
    <circle cx="100" cy="100" r="91" fill="none" stroke={W} stroke-opacity="0.14" />
  {/if}

  <g clip-path="url(#{id}c)"><g class="lt"><rect x="70" y="-60" width="60" height="320" transform="rotate(32 100 100)" fill="url(#{id}g)" fill-opacity={look === 'c' ? 0.25 : 0.6} /></g></g>
  {#if size >= 160 && !off}
    <g clip-path="url(#{id}a)"><g class="gl" bind:this={glint}><rect x="78" y="-60" width="44" height="320" transform="rotate(32 100 100)" fill="url(#{id}g)" /></g></g>
  {/if}

  {#if mark && !off}
    {@const ink = m.hi}
    <g transform="translate(100 {small ? 170 : 174}) scale({small ? 1.3 : 1})">
      <rect x={-plate / 2} y="-12" width={plate} height="30" rx="15" fill="rgb(0, 0, 0)" fill-opacity="0.4" />
      <rect x={-plate / 2} y="-15" width={plate} height="30" rx="15" fill="url(#{id}r)" />
      <rect x={-plate / 2 + 0.5} y="-14.5" width={plate - 1} height="29" rx="14.5" fill="none" stroke={m.deep} stroke-opacity="0.6" />
      <rect x={-plate / 2 + (look === 'b' ? 3.4 : 2.4)} y={look === 'b' ? -11.6 : -12.6} width={plate - (look === 'b' ? 6.8 : 4.8)} height={look === 'b' ? 23.2 : 25.2} rx="12.6" fill={look === 'b' ? m.deep : K} />
      {#if mark === 'top'}
        <path d={STAR} transform="scale(0.6)" fill={ink} stroke={ink} stroke-width="2" stroke-linejoin="round" />
      {:else}
        {#each num.glyphs as g, i (i)}
          {#if g.c === 'I'}<rect x={g.x - 1.9} y="-6.5" width="3.8" height="13" fill={ink} />
          {:else}<path d={g.c === 'V' ? 'M-3.3-6.5L0 2.8L3.3-6.5' : 'M-3.3-6.5L3.3 6.5M3.3-6.5L-3.3 6.5'} transform="translate({g.x} 0)" fill="none" stroke={ink} stroke-width="3" />{/if}
        {/each}
        <rect x={-num.span / 2 - 2.1} y="-7.4" width={num.span + 4.2} height="2.4" fill={ink} />
        <rect x={-num.span / 2 - 2.1} y="5" width={num.span + 4.2} height="2.4" fill={ink} />
      {/if}
    </g>
  {/if}
</svg>

<style>
  .mdl { display: block; flex: none; }
  .lt { transform: translate(calc(-34px + var(--gx, 0) * 70px), calc(var(--gy, 0) * 40px)); }
  .gl { opacity: 0; }
  .mdl :global(.z) { transition: none; will-change: auto; }
  :global(html.lowfx) .lt { transform: translate(-34px, 0); }
  @media (prefers-reduced-motion: reduce) { .lt { transform: translate(-34px, 0); } }
</style>
