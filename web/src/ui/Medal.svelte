<script module lang="ts">
  // review only: ?badges=1 shows seven medals as enamel badges, each with its own outline (public/medals/<code>-<metal>.webp,
  // still pictures of ui/badge3d's drawing; the badge's own screen turns the real thing). The other medals stay as they are
  const look = new URLSearchParams(globalThis.location?.search).get('badges') === '1';
  const NEW = ['creator_found', 'streak', 'regular', 'coder', 'first_in', 'forum', 'first50'];
  export const newBadge = (code: string): boolean => look && NEW.includes(code);
</script>

<script lang="ts">
  // An achievement's art (awards plan): one inline drawing of the app's (ui/Medallion: a medal with its level on it, a
  // one-time award without), an owner's coin (one picture, coinOf), else a pin (ui/Pin, a shield with its emoji).
  // Iridescence lives inside one object, never smeared over text.
  import type { Achievement } from '../lib/api';
  import Emoji from './Emoji.svelte';
  import Medallion from './Medallion.svelte';
  import Pin from './Pin.svelte';
  import { awardTier, coinOf, isMedal, isMedallion, metalLetter, yearOf } from '../lib/awards';
  import type { Metal } from './metals';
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

{#if newBadge(a.code) && !hidden}<span class="medal pic badge" class:none={a.level === 0} style="width:{size}px;height:{size}px"><img src={`medals/${a.code}-${metal}.webp`} alt="" width={size} height={size} loading="lazy" decoding="async" draggable="false" /></span>
{:else if coin}<span class="medal pic" class:none={a.level === 0} style="width:{size}px;height:{size}px"><img src={`emoji/${coin}.webp`} srcset={`emoji/sm/${coin}.webp 192w, emoji/${coin}.webp 512w`} sizes="{size}px" alt="" width={size} height={size} decoding="async" draggable="false" /></span>
{:else if isMedallion(a) && !hidden}<span class="medal vec" class:none={a.level === 0} style="width:{size}px;height:{size}px">
  <Medallion code={a.code} {metal} {mark} level={a.level} off={a.level === 0} {size} />
</span>
{:else if !medal && !isMedallion(a)}<Pin color="rgb(47, 91, 234)" emoji={a.emoji} year={a.level ? yearOf(a.at) : undefined} off={a.level === 0} {hidden} {size} />
{:else}<span class="medal emo" class:none={a.level === 0} style="width:{size}px;height:{size}px">
  {#if hidden}<span class="q" style="font-size:{Math.round(size * 0.4)}px">?</span>{:else}<Emoji name={a.emoji} size={Math.round(size * 0.58)} />{/if}
</span>{/if}

<style>
  .medal { position: relative; flex: none; border-radius: 50%; display: inline-flex; }
  .vec:not(.none) { box-shadow: 0 4px 10px -2px rgba(0, 0, 0, 0.45); }
  .vec.none { filter: grayscale(1); opacity: 0.38; }
  /* the owner's drawn coin: the picture is the whole medal; its shadow is the round box's, not a drop-shadow filter on
     the image (WebKit draws a filtered image through a square buffer: a light square round the coin, sometimes) */
  .pic img { width: 100%; height: 100%; object-fit: contain; }
  .pic:not(.none, .badge) { box-shadow: 0 4px 8px rgba(0, 0, 0, 0.45); } /* a badge has its own outline: no round shadow */
  .pic.none img { filter: grayscale(1); opacity: 0.38; }
  /* a medal not drawn yet, or a secret one not earned: its emoji, or a question mark, on a plain disc */
  .emo { align-items: center; justify-content: center; background: radial-gradient(70% 70% at 35% 25%, var(--surface-3), var(--surface)); box-shadow: inset 0 0 0 3px var(--line-2); }
  .emo.none :global(img) { filter: grayscale(1); opacity: 0.38; }
  .q { font-weight: 800; color: var(--text-3); }
</style>
