<script lang="ts">
  // An achievement's art (awards plan): the app's own awards as enamel badges (a still picture of ui/badge3d's drawing in the
  // level's metal, the level on a small plate; the award's own screen turns the real one), an owner's coin (one picture,
  // coinOf), else a pin (ui/Pin, a shield with its emoji).
  // Iridescence lives inside one object, never smeared over text.
  import type { Achievement } from '../lib/api';
  import Emoji from './Emoji.svelte';
  import Pin from './Pin.svelte';
  import { awardTier, coinOf, hasBadge, isMedal, isMedallion, metalLetter, yearOf } from '../lib/awards';
  import { METALS, type Metal } from './metals';
  let { a, size = 64 }: { a: Achievement; size?: number } = $props();

  const hidden = $derived(a.secret && a.level === 0);
  const coin = $derived(coinOf(a));
  const medal = $derived(isMedal(a));
  // the level on a new medal: its numeral, the last level's star when that level has a name of its own (Legend);
  // none on a one-level medal (in gold: Admin's rows of the manual ones)
  const mark = $derived.by(() => { const l = a.levels.length < 2 || !a.level ? '' : awardTier(a, a.level); return !l || /^[IVX]+$/.test(l) ? l : 'top'; });
  // a one-level one is gold; Club founder silver, as it was
  const metal = $derived((a.levels.length > 1 ? metalLetter(a) : a.code === 'club_founder' ? 's' : 'g') as Metal);
</script>

{#if hasBadge(a) && !hidden}<span class="medal pic badge" class:none={a.level === 0} style="width:{size}px;height:{size}px"><img src={`medals/${a.code}-${metal}.webp`} alt="" width={size} height={size} loading="lazy" decoding="async" draggable="false" />
  {#if mark}<b class="lv" style:font-size={`${Math.max(9, Math.round(size * 0.2))}px`} style:--hi={METALS[metal].hi} style:--body={METALS[metal].body} style:--deep={METALS[metal].deep}>{mark === 'top' ? '★' : mark}</b>{/if}</span>
{:else if coin}<span class="medal pic" class:none={a.level === 0} style="width:{size}px;height:{size}px"><img src={`emoji/${coin}.webp`} srcset={`emoji/sm/${coin}.webp 192w, emoji/${coin}.webp 512w`} sizes="{size}px" alt="" width={size} height={size} decoding="async" draggable="false" /></span>
{:else if !medal && !isMedallion(a)}<Pin color="rgb(47, 91, 234)" emoji={a.emoji} year={a.level ? yearOf(a.at) : undefined} off={a.level === 0} {hidden} {size} />
{:else}<span class="medal emo" class:none={a.level === 0} style="width:{size}px;height:{size}px">
  {#if hidden}<span class="q" style="font-size:{Math.round(size * 0.4)}px">?</span>{:else}<Emoji name={a.emoji} size={Math.round(size * 0.58)} />{/if}
</span>{/if}

<style>
  .medal { position: relative; flex: none; border-radius: 50%; display: inline-flex; }
  /* the owner's drawn coin: the picture is the whole medal; its shadow is the round box's, not a drop-shadow filter on
     the image (WebKit draws a filtered image through a square buffer: a light square round the coin, sometimes) */
  .pic img { width: 100%; height: 100%; object-fit: contain; }
  .pic:not(.none, .badge) { box-shadow: 0 4px 8px rgba(0, 0, 0, 0.45); } /* a badge has its own outline: no round shadow */
  .pic.none img { filter: grayscale(1); opacity: 0.38; }
  .badge.none img { opacity: 0.5; } /* an outline of its own, no disc behind it: a little more of it, to read at 40 px */
  /* the level on a plate of its metal at the badge's foot, readable on either ground */
  .lv { position: absolute; left: 50%; bottom: -4%; translate: -50% 0; padding: 0 0.38em; border-radius: 1em; font-weight: 800; line-height: 1.3;
    letter-spacing: 0.02em; color: var(--deep); background: linear-gradient(var(--hi), var(--body)); box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.28), 0 1px 3px rgba(0, 0, 0, 0.35); }
  /* a medal not drawn yet, or a secret one not earned: its emoji, or a question mark, on a plain disc */
  .emo { align-items: center; justify-content: center; background: radial-gradient(70% 70% at 35% 25%, var(--surface-3), var(--surface)); box-shadow: inset 0 0 0 3px var(--line-2); }
  .emo.none :global(img) { filter: grayscale(1); opacity: 0.38; }
  .q { font-weight: 800; color: var(--text-3); }
</style>
