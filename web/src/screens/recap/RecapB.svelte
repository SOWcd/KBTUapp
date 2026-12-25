<script lang="ts">
  // Look B, the deck: every fact is a card of the ticket's black glass (the same paint in both themes, as printed things
  // are), swiped sideways with the next one's edge in view; the number is polished metal whose one light stays inside
  // its strokes and slides with the phone's tilt. The last card is the picture and its ways out. The phone's own scroll
  // moves it: nothing here runs per frame.
  import type { Snippet } from 'svelte';
  import { rw } from '../../lib/i18n/recap';
  import type { Page } from '../../lib/recap';
  import { haptic } from '../../lib/tg';
  import { glass } from '../../ui/glass';
  import { big } from './paint';

  let { pages, ready, i = $bindable(), finale }: { pages: Page[]; ready: boolean; i: number; finale: Snippet } = $props();
  function slid(e: Event) {
    const deck = e.currentTarget as HTMLElement, card = deck.firstElementChild as HTMLElement | null;
    if (!card) return;
    const at = Math.round(deck.scrollLeft / (card.offsetWidth + parseFloat(getComputedStyle(deck).columnGap || '0')));
    if (at !== i) { i = at; haptic.select(); }
  }
</script>

<div class="b">
  <div class="deck" onscroll={slid}>
    {#each pages as p, k (p.key)}
      <article class="card" class:on={k === i} style:--n={Math.max(3, big(p).length)} use:glass>
        <p class="top"><span>{rw(p.own ? 'mine' : 'campus')}</span><span class="num">{k + 1} / {pages.length}</span></p>
        <p class="val">{big(p)}</p>
        <p class="line">{p.line}</p>
      </article>
    {/each}
    {#if ready}<section class="card last" class:on={i >= pages.length}>{@render finale()}</section>
    {:else}<div class="card on wait"></div>{/if}
  </div>
  <div class="dots" aria-hidden="true">{#each { length: pages.length + 1 }, k}<i class:on={ready && k === i}></i>{/each}</div>
</div>

<style>
  .b { display: flex; flex-direction: column; gap: var(--s-4); height: 100%; }
  /* the deck is as wide as the screen; a card takes 84% of it, so both neighbours' edges show */
  .deck { flex: 1; min-height: 0; display: flex; gap: var(--s-3); margin: 0 calc(-1 * var(--gutter)); padding: 0 8%; overflow-x: auto; overscroll-behavior-x: contain;
    scroll-snap-type: x mandatory; scrollbar-width: none; container-type: inline-size; align-items: center; }
  .deck::-webkit-scrollbar { display: none; }
  .card { flex: 0 0 100%; box-sizing: border-box; min-width: 0; height: 100%; max-height: 520px; display: flex; flex-direction: column; padding: var(--s-6); border-radius: var(--r-2xl); scroll-snap-align: center;
    background: var(--ticket-glass); box-shadow: inset 0 0 0 1px var(--ticket-line), inset 0 1px 0 var(--ticket-dot); color: white;
    opacity: 0.4; transform: scale(0.94); transition: opacity var(--t-base) var(--ease), transform var(--t-slow) var(--ease-spring); }
  .card.on { opacity: 1; transform: none; }
  .card.last { max-height: none; padding: 0; border-radius: 0; background: none; box-shadow: none; color: inherit; }
  .wait { animation: breathe 1.6s ease-in-out infinite alternate; }
  @keyframes breathe { to { opacity: 0.55; } }
  .top { display: flex; justify-content: space-between; gap: var(--s-3); margin: 0; font: var(--type-cap); color: var(--ticket-text-2); }
  /* as big as its card lets it be: --n is its length in letters (cqw: the deck's own width; without it, the em size) */
  .val { margin: auto 0 var(--s-3); font: 700 4.2em/0.95 var(--font-display); font-size: min(calc(134cqw / var(--n)), 40cqw); letter-spacing: -0.045em; white-space: nowrap; }
  @supports ((-webkit-background-clip: text) or (background-clip: text)) {
    .val { color: transparent; -webkit-background-clip: text; background-clip: text;
      background-image: linear-gradient(100deg, white 36%, var(--ticket-text-2) 49%, white 62%); background-size: 240% 100%; background-position: calc(50% + var(--gx, 0) * 70%) 0; }
  }
  .line { min-height: 5em; margin: 0; font: var(--type-row); text-wrap: balance; overflow-wrap: break-word; }
  .dots { flex: none; display: flex; justify-content: center; gap: var(--s-2); }
  .dots i { width: 6px; height: 6px; border-radius: var(--r-full); background: var(--fill-2); transition: background-color var(--t-base) var(--ease); }
  .dots i.on { background: var(--text); }
  @media (prefers-reduced-motion: reduce) { .wait { animation: none; } }
  :global(html.lowfx) .wait { animation: none; }
</style>
