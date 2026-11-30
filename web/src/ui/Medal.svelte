<script lang="ts">
  // An achievement's art (awards plan): a medal, or a pin (one time: ui/Pin, a shield). A medal is round, one inline
  // drawing (ui/Medallion): its picture floats with the tilt under the still bezel, whose metal is the level, the level
  // itself on a plate at its foot. The owner's coins are one picture each (coinOf); the app's own drawn pins are still
  // layers (lib/awards layersOf). Iridescence lives inside one object, never smeared over text.
  import type { Achievement } from '../lib/api';
  import Emoji from './Emoji.svelte';
  import Medallion from './Medallion.svelte';
  import Pin from './Pin.svelte';
  import { PIN_SHAPE, ZNAKI, artOf, awardTier, coinOf, isMedal, isMedallion, layersOf, metalLetter, yearOf } from '../lib/awards';
  let { a, size = 64 }: { a: Achievement; size?: number } = $props();

  const hidden = $derived(a.secret && a.level === 0);
  const coin = $derived(coinOf(a));
  const medal = $derived(isMedal(a));
  // the level on a new medal: its numeral, the last level's star when that level has a name of its own (Legend);
  // none on a one-level medal (in gold: Honor medal, Admin's rows of the manual ones)
  const mark = $derived.by(() => { const l = a.levels.length < 2 || !a.level ? '' : awardTier(a, a.level); return !l || /^[IVX]+$/.test(l) ? l : 'top'; });
  const vb = $derived(artOf(a).startsWith('layer_vb_')); // the temporary vector set: round, no shield
  const zn = $derived(vb ? undefined : ZNAKI[a.emoji]);
  const layers = $derived(layersOf(artOf(a)));
</script>

{#if coin}<span class="medal pic" class:none={a.level === 0} style="width:{size}px;height:{size}px"><img src={`emoji/${coin}.webp`} srcset={`emoji/sm/${coin}.webp 192w, emoji/${coin}.webp 512w`} sizes="{size}px" alt="" width={size} height={size} decoding="async" draggable="false" /></span>
{:else if isMedallion(a) && !hidden}<span class="medal vec" class:none={a.level === 0} style="width:{size}px;height:{size}px">
  <Medallion code={a.code} metal={(a.levels.length < 2 ? 'g' : metalLetter(a)) as 'b' | 's' | 'g' | 'l'} {mark} level={a.level} off={a.level === 0} {size} />
</span>
{:else if !medal && !layers}<Pin color={zn?.field ?? 'rgb(47, 91, 234)'} emoji={a.emoji} metal={zn?.metal} year={a.level ? yearOf(a.at, zn?.year) : undefined} off={a.level === 0} {hidden} {size} />
{:else if layers && !hidden}<span class="medal lay" class:shield={!!zn && PIN_SHAPE === 'shield'} class:none={a.level === 0} style="width:{size}px;height:{size}px">
  {#if size >= 96 && !vb && !(zn && PIN_SHAPE === 'shield')}<img class="rib" src={`medals/ribbon-${zn?.metal ?? 'g'}.svg`} alt="" draggable="false" />{/if}
  {#each layers as [n, z] (n)}
    <img class:z={z !== 0} style:--z={z ? (z * size * 0.03).toFixed(1) : null} src={`medals/${n}.svg`} alt="" draggable="false" />
  {/each}
</span>
{:else}<span class="medal emo" class:none={a.level === 0} style="width:{size}px;height:{size}px">
  {#if hidden}<span class="q" style="font-size:{Math.round(size * 0.4)}px">?</span>{:else}<Emoji name={a.emoji} size={Math.round(size * 0.58)} />{/if}
</span>{/if}

<style>
  .medal { position: relative; flex: none; border-radius: 50%; display: inline-flex; }
  .lay > img { position: absolute; inset: 0; width: 100%; height: 100%; }
  .lay:not(.none), .vec:not(.none) { box-shadow: 0 4px 10px -2px rgba(0, 0, 0, 0.45); }
  /* a drawn pin in its shield (PIN_SHAPE): the shadow follows the outline */
  .lay.shield { border-radius: 0; }
  .lay.shield:not(.none) { box-shadow: none; filter: drop-shadow(0 4px 6px rgba(0, 0, 0, 0.35)); }
  .lay.none, .vec.none { filter: grayscale(1); opacity: 0.38; }
  /* the ribbon's two tails behind the disc, below it (its file is 512 x 640: the disc's box and a quarter more) */
  .lay .rib { height: 125%; }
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
