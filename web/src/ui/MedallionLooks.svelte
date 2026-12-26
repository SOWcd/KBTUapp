<script lang="ts">
  // Review only (?badges=a|b, ui/Medal; its own chunk, never loaded without the parameter): the medals' pictures drawn
  // anew, two ways the owner picks from, on seven of them (ui/Medal's NEW). The body is one for both: a lens of black
  // glass in a thin bezel of the level's metal, the level on its plate; what differs is the picture alone.
  //   a  objects: each medal a thing of liquid chrome, ray-marched once and kept as a picture (public/medals/<code>.webp,
  //      384 px, and sm/ at 128 px for a row): linked rings, a flame, the punched pass, a branch merged, the sun over
  //      still water, the speech with the flame cut in it, the numerals
  //   b  echoes: a flat white sign with its outline repeated out to the rim, fainter each time, as engraved rings
  //      (true offsets: a wide stroke, a narrower dark one over it); the rings go on a small medal, the sign grows
  // No filters. Motion as ui/Medallion: the picture rides the tilt, and at full size a rare glint crosses the face.
  // The one picked moves into ui/Medallion for every medal and this file goes.
  import { STAR } from './emblems';
  import { METALS, type Metal } from './metals';
  let { look, code, metal = 'g', mark = '', size = 64, off = false }: {
    look: string; code: string; metal?: Metal; mark?: string; size?: number; off?: boolean;
  } = $props();
  const id = $props.id();

  // b: s a solid, l a line, k cut out of the solid, kd a dotted cut; echo: what the rings follow when not the whole
  // sign; clip: where the rings may show (the sun's stay above its horizon)
  type Sign = { core: [string, string][]; echo?: string; clip?: string };
  const SIGNS: Record<string, Sign> = {
    creator_found: { core: [['k', 'M-52 0a32 32 0 1 0 64 0a32 32 0 1 0-64 0ZM-12 0a32 32 0 1 0 64 0a32 32 0 1 0-64 0Z'], ['l', 'M-52 0a32 32 0 1 0 64 0a32 32 0 1 0-64 0ZM-12 0a32 32 0 1 0 64 0a32 32 0 1 0-64 0Z'], ['s', 'M0-25A32 32 0 0 1 0 25A32 32 0 0 1 0-25Z']] },
    streak: { core: [['s', 'M8-50C11-28 32-17 32 7A32 32 0 0 1-32 7C-32-12-15-20-12-38C-5-32 0-27 0-20C5-30 10-38 8-50Z'], ['k', 'M0 29C-10 29-14 19-9 11C-6 6-2 3 0-7C3 3 12 9 11 20C10 26 7 29 0 29Z']] },
    regular: { core: [['s', 'M-38-26H38a7 7 0 0 1 7 7V-6.5a6.5 6.5 0 0 0 0 13V19a7 7 0 0 1-7 7H-38a7 7 0 0 1-7-7V6.5a6.5 6.5 0 0 0 0-13V-19a7 7 0 0 1 7-7Z'], ['k', 'M-24 0a10 10 0 1 0 20 0a10 10 0 1 0-20 0Z'], ['kd', 'M21-18V18']] },
    coder: { core: [['l', 'M-18-36V36M22 22V-2A32 32 0 0 0-10-36'], ['s', 'M-30-36a12 12 0 1 0 24 0a12 12 0 1 0-24 0ZM-29 36a11 11 0 1 0 22 0a11 11 0 1 0-22 0ZM11 24a11 11 0 1 0 22 0a11 11 0 1 0-22 0Z']], echo: 'M-18-36V36M22 24V-2A32 32 0 0 0-10-36' },
    first_in: { core: [['s', 'M-30 14A30 30 0 0 1 30 14Z'], ['l', 'M-52 28H52M-32 42H32M-14 56H14']], echo: 'M-30 14A30 30 0 0 1 30 14', clip: 'M-100-100H100V14H-100Z' },
    forum: { core: [['s', 'M-26-34H26a12 12 0 0 1 12 12V6a12 12 0 0 1-12 12H-2L-17 33V18H-26a12 12 0 0 1-12-12V-22a12 12 0 0 1 12-12Z'], ['k', 'M2-27C4-17 16-11 16 2A16 16 0 0 1-16 2C-16-7-9-11-7-20C-3-16 0-13 0-10C1-16 3-21 2-27Z']] },
    first500: { core: [['l', 'M-31-24H-51L-53.5-3C-49-7-31-8-31 9C-31 18-38 24-45 24C-50 24-54 21-55.5 17M-13-11a13 13 0 0 1 26 0V11a13 13 0 0 1-26 0ZM29-11a13 13 0 0 1 26 0V11a13 13 0 0 1-26 0Z']] },
  };
  const RINGS = [150, 116, 90, 70, 54, 42].map((g, i) => ({ off: 15 + i * 10, ink: `rgb(${g}, ${g}, ${g + 6})` })).reverse();

  const m = $derived(METALS[metal]);
  const small = $derived(size < 80);
  const sg = $derived(SIGNS[code] ?? SIGNS.regular);
  const echo = $derived(sg.echo ?? sg.core.filter(([k]) => k === 'l' || k === 's').map(([, d]) => d).join(''));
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
    <radialGradient id="{id}b" cx="0.34" cy="0.2" r="0.95"><stop offset="0" stop-color="rgb(52, 54, 64)" /><stop offset="0.5" stop-color="rgb(17, 18, 23)" /><stop offset="1" stop-color="rgb(2, 2, 4)" /></radialGradient>
    <linearGradient id="{id}w" gradientUnits="userSpaceOnUse" x1="-30" y1="-60" x2="30" y2="60"><stop offset="0" stop-color={W} /><stop offset="1" stop-color="rgb(170, 176, 192)" /></linearGradient>
    <linearGradient id="{id}h" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color={W} stop-opacity="0.16" /><stop offset="1" stop-color={W} stop-opacity="0" /></linearGradient>
    <linearGradient id="{id}g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color={W} stop-opacity="0" /><stop offset="0.5" stop-color={W} stop-opacity="0.3" /><stop offset="1" stop-color={W} stop-opacity="0" /></linearGradient>
    <clipPath id="{id}c"><circle cx="100" cy="100" r="90" /></clipPath>
    <clipPath id="{id}a"><circle cx="100" cy="100" r="100" /></clipPath>
    {#if sg.clip}<clipPath id="{id}x"><path d={sg.clip} /></clipPath>{/if}
  </defs>

  <!-- the bezel in the level's metal (wider on a small medal, to be seen), the lens -->
  <circle cx="100" cy="100" r="100" fill="url(#{id}v)" />
  <circle cx="100" cy="100" r="98" fill="url(#{id}r)" />
  <circle cx="100" cy="100" r={small ? 90 : 92.5} fill="url(#{id}v)" />
  <circle cx="100" cy="100" r={small ? 88 : 91} fill={look === 'a' ? `url(#${id}b)` : K} />

  {#if look === 'a'}
    <g clip-path="url(#{id}c)"><ellipse cx="100" cy="30" rx="80" ry="44" fill="url(#{id}h)" /></g>
    <g class="z" style:--z={6}><image href="medals/{small ? 'sm/' : ''}{code}.webp" x="24" y="24" width="152" height="152" /></g>
  {:else}
    <g clip-path="url(#{id}c)"><g transform="translate(100 {code === 'first_in' ? 96 : 100}) scale({small ? 1.22 : 1})" fill="none" stroke-linecap="round" stroke-linejoin="round">
      {#if !small}
        <g clip-path={sg.clip ? `url(#${id}x)` : undefined}>
          {#each RINGS as r (r.off)}<path d={echo} stroke={r.ink} stroke-width={2 * r.off + 1.5} /><path d={echo} stroke={K} stroke-width={2 * r.off - 1.5} />{/each}
        </g>
      {/if}
      <g class="z" style:--z={5}>
        {#each sg.core as [k, d], i (i)}
          {#if k === 's'}<path {d} fill="url(#{id}w)" stroke="url(#{id}w)" stroke-width="2" />
          {:else if k === 'k'}<path {d} fill={K} />
          {:else if k === 'kd'}<path {d} stroke={K} stroke-width="4.5" stroke-dasharray="0.1 9" />
          {:else}<path {d} stroke="url(#{id}w)" stroke-width={small ? 9 : 6.5} />{/if}
        {/each}
      </g>
    </g></g>
    <g clip-path="url(#{id}c)"><ellipse cx="100" cy="30" rx="80" ry="44" fill="url(#{id}h)" /></g>
  {/if}

  <g clip-path="url(#{id}c)"><g class="lt"><rect x="70" y="-60" width="60" height="320" transform="rotate(32 100 100)" fill="url(#{id}g)" fill-opacity="0.4" /></g></g>
  {#if size >= 160 && !off}
    <g clip-path="url(#{id}a)"><g class="gl" bind:this={glint}><rect x="78" y="-60" width="44" height="320" transform="rotate(32 100 100)" fill="url(#{id}g)" /></g></g>
  {/if}

  {#if mark && !off}
    <g transform="translate(100 {small ? 170 : 174}) scale({small ? 1.3 : 1})">
      <rect x={-plate / 2} y="-12" width={plate} height="30" rx="15" fill="rgb(0, 0, 0)" fill-opacity="0.4" />
      <rect x={-plate / 2} y="-15" width={plate} height="30" rx="15" fill="url(#{id}r)" />
      <rect x={-plate / 2 + 0.5} y="-14.5" width={plate - 1} height="29" rx="14.5" fill="none" stroke={m.deep} stroke-opacity="0.6" />
      <rect x={-plate / 2 + 2.4} y="-12.6" width={plate - 4.8} height="25.2" rx="12.6" fill={K} />
      {#if mark === 'top'}
        <path d={STAR} transform="scale(0.6)" fill={m.hi} stroke={m.hi} stroke-width="2" stroke-linejoin="round" />
      {:else}
        {#each num.glyphs as g, i (i)}
          {#if g.c === 'I'}<rect x={g.x - 1.9} y="-6.5" width="3.8" height="13" fill={m.hi} />
          {:else}<path d={g.c === 'V' ? 'M-3.3-6.5L0 2.8L3.3-6.5' : 'M-3.3-6.5L3.3 6.5M3.3-6.5L-3.3 6.5'} transform="translate({g.x} 0)" fill="none" stroke={m.hi} stroke-width="3" />{/if}
        {/each}
        <rect x={-num.span / 2 - 2.1} y="-7.4" width={num.span + 4.2} height="2.4" fill={m.hi} />
        <rect x={-num.span / 2 - 2.1} y="5" width={num.span + 4.2} height="2.4" fill={m.hi} />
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
