<script lang="ts">
  // An achievement's art (awards plan): a medal, or a pin (one time: ui/Pin, a shield). A medal is round, drawn
  // in layers (lib/awards layersOf): the field, the picture and its near part float with the tilt (base.css .z, the
  // glass's --gx/--gy from above) under the still rim, whose metal is the level; from 96 px it hangs on a ribbon of that
  // metal, from 160 px (the award card, the unlock) its name is engraved round the band, as on the owner's coins, and the
  // level's numeral sits on the rim. The owner's coins and the other whole coins are one picture each (coinOf).
  // Iridescence lives inside one object, never smeared over text. Season ticket is the new look's pilot: one inline
  // SVG (ui/Medallion), no layer files, no ribbon, its level always on it.
  import type { Achievement } from '../lib/api';
  import Emoji from './Emoji.svelte';
  import Medallion, { isMedallion } from './Medallion.svelte';
  import Pin from './Pin.svelte';
  import { PIN_SHAPE, ZNAKI, artOf, awardTier, coinOf, isMedal, layersOf, legendOf, metalLetter, yearOf } from '../lib/awards';
  let { a, size = 64 }: { a: Achievement; size?: number } = $props();

  const hidden = $derived(a.secret && a.level === 0);
  const coin = $derived(coinOf(a));
  const medal = $derived(isMedal(a));
  const vb = $derived(artOf(a).startsWith('layer_vb_')); // the temporary vector set: round, no shield
  const glyph = $derived(artOf(a).startsWith('layer_ac_')); // the emoji itself on a field and rim (Chief activist, People of the app's)
  const zn = $derived(vb ? undefined : ZNAKI[a.emoji]);
  const layers = $derived(layersOf(artOf(a)));
  const legend = $derived(size >= 160 && a.level > 0 ? legendOf(artOf(a)) : null);
  // the light on the metal: a specular band over the rim and the relief alone (masked by their
  // own files), moving with the tilt (--gx/--gy from the glass above; still in a list, where nothing writes them). The
  // round medals but Recruiter, earned
  const lit = $derived(a.level > 0 && !!legendOf(artOf(a)) && layers);
  const metalMask = $derived(lit ? layers!.filter(([n]) => !n.endsWith('-field')).map(([n]) => `url(medals/${n}.svg)`).join(', ') : '');
  // ...and at full size, every 4-8 s, a short glint running along the band: transform and opacity only (WAAPI), none
  // under power saving or reduced motion
  let spark = $state<HTMLElement>();
  $effect(() => {
    const el = spark;
    if (!el || document.documentElement.classList.contains('lowfx') || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    let timer = 0;
    const next = () => (timer = window.setTimeout(() => {
      const from = -70 + Math.random() * 60; // starts round the upper left, where the light comes from
      el.animate([{ transform: `rotate(${from}deg)`, opacity: 0 }, { opacity: 1, offset: 0.25 }, { opacity: 1, offset: 0.7 }, { transform: `rotate(${from + 150}deg)`, opacity: 0 }],
        { duration: 1100, easing: 'cubic-bezier(.45, 0, .3, 1)' });
      next();
    }, 4000 + Math.random() * 4000));
    next();
    return () => clearTimeout(timer);
  });
</script>

{#if coin}<span class="medal pic" class:none={a.level === 0} style="width:{size}px;height:{size}px"><img src={`emoji/${coin}.webp`} srcset={`emoji/sm/${coin}.webp 192w, emoji/${coin}.webp 512w`} sizes="{size}px" alt="" width={size} height={size} decoding="async" draggable="false" /></span>
{:else if isMedallion(a)}<span class="medal vec" class:none={a.level === 0} style="width:{size}px;height:{size}px">
  <Medallion metal={metalLetter(a) as 'b' | 's' | 'g' | 'l'} tier={a.levels.length < 2 ? 0 : a.levels.length >= 4 && a.level === a.levels.length ? 'top' : (Math.min(a.level, 3) as 0 | 1 | 2 | 3)} off={a.level === 0} {size} />
</span>
{:else if !medal && !layers}<Pin color={zn?.field ?? 'rgb(47, 91, 234)'} emoji={a.emoji} metal={zn?.metal} year={a.level ? yearOf(a.at, zn?.year) : undefined} off={a.level === 0} {hidden} {size} />
{:else if layers && !hidden}<span class="medal lay" class:shield={!!zn && PIN_SHAPE === 'shield'} class:none={a.level === 0} style="width:{size}px;height:{size}px">
  {#if size >= 96 && !vb && !(zn && PIN_SHAPE === 'shield')}<img class="rib" src={`medals/ribbon-${zn?.metal ?? metalLetter(a)}.svg`} alt="" draggable="false" />{/if}
  {#each layers as [n, z] (n)}
    {#if glyph && z === 0}
      <span class="glyph z" style:--z={(size * 0.015).toFixed(1)}><Emoji name={a.emoji} size={Math.round(size * 0.48)} /></span>
    {/if}
    <img class:z={z !== 0} style:--z={z ? (z * size * 0.03).toFixed(1) : null} src={`medals/${n}.svg`} alt="" draggable="false" />
  {/each}
  {#if legend}<img src={`medals/${legend}.svg`} alt="" draggable="false" />{/if}
  {#if lit}<i class="glint" style="-webkit-mask-image:{metalMask};mask-image:{metalMask}"></i>{/if}
  {#if legend}<i class="spark" bind:this={spark}></i>{/if}
  {#if size >= 160 && a.level > 0 && a.levels.length > 1}<span class="lv {metalLetter(a)}" style:font-size="{Math.round(size * 0.075)}px">{awardTier(a, a.level)}</span>{/if}
</span>
{:else}<span class="medal emo" class:none={a.level === 0} style="width:{size}px;height:{size}px">
  {#if hidden}<span class="q" style="font-size:{Math.round(size * 0.4)}px">?</span>{:else}<Emoji name={a.emoji} size={Math.round(size * 0.58)} />{/if}
</span>{/if}

<style>
  .medal { position: relative; flex: none; border-radius: 50%; display: inline-flex; }
  .glyph { position: absolute; inset: 0; display: grid; place-items: center; }
  .lay > img { position: absolute; inset: 0; width: 100%; height: 100%; }
  .lay:not(.none), .vec:not(.none) { box-shadow: 0 4px 10px -2px rgba(0, 0, 0, 0.45); }
  /* a drawn pin in its shield (PIN_SHAPE): the shadow follows the outline */
  .lay.shield { border-radius: 0; }
  .lay.shield:not(.none) { box-shadow: none; filter: drop-shadow(0 4px 6px rgba(0, 0, 0, 0.35)); }
  .lay.none, .vec.none { filter: grayscale(1); opacity: 0.38; }
  /* the specular band: a soft diagonal light, its place the phone's tilt; the masks (the rim's and the relief's files)
     keep it on the metal. Screen-blended: it only lightens */
  .glint { position: absolute; inset: 0; pointer-events: none; mix-blend-mode: screen; -webkit-mask-size: 100% 100%; mask-size: 100% 100%;
    background: linear-gradient(120deg, transparent 38%, rgba(255, 248, 230, 0.22) 45%, rgba(255, 255, 255, 0.6) 50%, rgba(255, 248, 230, 0.22) 55%, transparent 62%) no-repeat;
    background-size: 260% 260%; background-position: calc(30% - var(--gx, 0) * 70%) calc(30% - var(--gy, 0) * 70%); }
  :global(html.lowfx) .glint { background-position: 30% 30%; }
  @media (prefers-reduced-motion: reduce) { .glint { background-position: 30% 30%; } }
  /* the rare glint along the band: a narrow bright arc on the band's ring alone, turned by the script above */
  .spark { position: absolute; inset: 0; border-radius: 50%; pointer-events: none; opacity: 0; mix-blend-mode: screen;
    background: conic-gradient(from 0deg, transparent 0deg 326deg, rgba(255, 248, 225, 0.9) 350deg, #FFFFFF 356deg, transparent 360deg);
    -webkit-mask-image: radial-gradient(closest-side, transparent 74%, #000 76%, #000 93%, transparent 95%); mask-image: radial-gradient(closest-side, transparent 74%, #000 76%, #000 93%, transparent 95%); }
  /* the ribbon's two tails behind the disc, below it (its file is 512 x 640: the disc's box and a quarter more) */
  .lay .rib { height: 125%; }
  /* the level on a small dark plate over the rim's foot, in the metal's colour */
  .lv { position: absolute; left: 50%; bottom: 1.5%; translate: -50% 0; padding: 2px 9px; border-radius: var(--r-full); background: rgba(10, 8, 20, 0.72);
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.25); font-weight: 800; letter-spacing: 0.08em; line-height: 1.3; }
  .lv.b { color: rgb(255, 205, 160); }
  .lv.s { color: rgb(232, 238, 250); }
  .lv.g, .lv.l { color: rgb(255, 222, 130); }
  /* the owner's drawn coin: the picture is the whole medal; its shadow is the round box's, not a drop-shadow filter on
     the image (WebKit draws a filtered image through a square buffer: a light square round the coin, sometimes) */
  .pic img { width: 100%; height: 100%; object-fit: contain; }
  .pic:not(.none) { box-shadow: 0 4px 8px rgba(0, 0, 0, 0.45); }
  .pic.none img { filter: grayscale(1); opacity: 0.38; }
  /* a future medal not drawn yet: its emoji on a plain disc */
  .emo { align-items: center; justify-content: center; background: radial-gradient(70% 70% at 35% 25%, var(--surface-3), var(--surface)); box-shadow: inset 0 0 0 3px var(--line-2); }
  .emo.none :global(img) { filter: grayscale(1); opacity: 0.38; }
  .q { font-weight: 800; color: var(--text-3); }
</style>
