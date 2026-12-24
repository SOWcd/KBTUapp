<script lang="ts">
  // My invite (referrals), the right square beside Friends, and my Recruiter's only home on my profile (my own shelf
  // hides it). The medal is the tile's one object, big, its layers floating with the tilt (glass.ts writes --gx/--gy
  // here), all its light inside it; how many came in the corner; under the title the nine levels as nine marks in the
  // card's ink, the next one filling. The medal opens its award view (the levels); the rest of the tile opens RefSheet
  // (my profile QR, Share). A student it brings counts once they sign in with KBTU.
  import type { Achievement, Me } from '../../lib/api';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { sheets } from '../../lib/state/sheets';
  import { achItem, achName, leftLine, nextOf } from '../../lib/awards';
  import { glass } from '../../ui/glass';
  import Medal from '../../ui/Medal.svelte';

  let { r, ach }: { r: NonNullable<Me['referrals']>; ach?: Achievement } = $props();
  const LEVELS = [1, 3, 5, 10, 15, 25, 50, 75, 100]; // as the server's ACHIEVEMENTS
  // my card's own Recruiter once it's loaded; until then the same from the count, so the tile never waits
  const a = $derived<Achievement>(ach && ach.count === r.count ? ach : {
    code: 'referral', emoji: 'megaphone_3d', secret: false, count: r.count, rarity: 0,
    level: LEVELS.filter((n) => n <= r.count).length, levels: LEVELS.map((need) => ({ need, reached: r.count >= need, rarity: 0 })),
  });
  const next = $derived(nextOf(a)?.need);
  const from = $derived(a.levels[a.level - 1]?.need ?? 0);
  const part = $derived(next ? Math.max(0.06, (r.count - from) / (next - from)) : 1);

  function open() { haptic.tap(); count('do.invite'); sheets.referral(r.code); }
</script>

<!-- a tap anywhere opens RefSheet; for screen readers and keyboards the title is that button and the medal its own (a
     button can't hold another: axe's nested-interactive, issue 362), so the tile itself is no button -->
<div class="sq surface" onclick={open} role="presentation">
  <span class="top">
    <button class="art" use:glass onclick={(e) => { e.stopPropagation(); haptic.tap(); sheets.award(achItem(a), true); }} aria-label={achName(a)}><Medal {a} size={80} /></button>
    <span class="cnt"><b class="num">{r.count}</b><i>{tn('ref.came', r.count)}</i></span>
  </span>
  <!-- its click goes up to the tile's (open) -->
  <button class="tx">
    <b>{t('ref.title')}</b>
    <span class="marks" aria-hidden="true">{#each a.levels as l, i (i)}<i><s style:transform="scaleX({l.reached ? 1 : i === a.level ? part : 0})"></s></i>{/each}</span>
    {#if next}<i class="left ellipsis">{leftLine(a)}</i>{/if}
  </button>
</div>

<style>
  .sq { position: relative; overflow: hidden; aspect-ratio: 1; min-height: min-content; display: flex; flex-direction: column; justify-content: space-between; padding: var(--s-3) 14px 14px; text-align: left; cursor: pointer; }
  .sq:active { transform: scale(0.97); }
  .top { display: flex; align-items: flex-start; justify-content: space-between; gap: 6px; }
  /* the medal: a small turn now and then */
  .art { display: flex; margin: -4px 0 0 -4px; border-radius: 50%; animation: nudge 4.8s ease-in-out 900ms infinite; }
  :global(html.lowfx) .art { animation: none; }
  @media (prefers-reduced-motion: reduce) { .art { animation: none; } }
  /* under a sheet (the award's full-screen blur) it would make the backdrop re-blur every frame: it waits */
  :global(html[data-sheet]) .art { animation-play-state: paused; }
  @keyframes nudge { 0%, 78%, 100% { transform: none; } 84% { transform: rotate(-6deg) scale(1.04); } 90% { transform: rotate(3deg); } }
  .cnt { display: flex; flex-direction: column; align-items: flex-end; padding-top: 2px; }
  .cnt b { font: 800 var(--fs-title)/1 var(--font-display); letter-spacing: -0.03em; }
  .cnt i { font: 500 var(--fs-sub)/1.3 var(--font-text); font-style: normal; color: var(--text-2); }
  .tx { display: flex; flex-direction: column; min-width: 0; padding: 0; }
  /* the tile gives as one, as when it was the button: base.css's press on every button would shrink and dim the words
     again inside it, so the tile dims instead (not while the medal, a button of its own, is pressed) */
  .tx:active { transform: none; opacity: 1; }
  .sq:active:not(:has(.art:active)) { opacity: 0.9; }
  .tx b { font: 700 var(--fs-body)/1.2 var(--font-text); }
  .left { margin-top: 5px; font: 500 var(--fs-cap)/1.2 var(--font-text); font-style: normal; color: var(--text-2); }
  /* 320 px: a 138 px square; the medal smaller and the padding tighter, so the count and the level line stay in it */
  @media (max-width: 359px) { .sq { padding: 10px 10px 11px; } .art { zoom: 0.7; } }
  /* the nine levels: a mark each, the next one filling as friends come */
  .marks { display: flex; gap: 3px; margin-top: var(--s-2); }
  .marks i { flex: 1; height: 4px; border-radius: var(--r-full); background: var(--fill); overflow: hidden; }
  .marks s { display: block; height: 100%; border-radius: inherit; background: var(--text); transform-origin: left; transition: transform 600ms var(--ease); }
</style>
