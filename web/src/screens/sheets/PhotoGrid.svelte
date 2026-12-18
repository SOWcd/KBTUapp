<script lang="ts">
  // Photos edge to edge, in two looks. An album's mosaic (the default): three a row, and of every nine the first and
  // the seventh stand large (two by two, the seventh at the right), so the page has a rhythm; four photos stand two a
  // row, two lie wide one over the other, one alone is the whole width. `wall`: the Gallery's months, plain squares
  // four a row (six on a wide screen). A tap calls `onopen`; `over` draws a caller's controls on a tile (a failed
  // upload's Retry and Remove); `from`: the first photo's number, where the wall is cut in months. Mine still
  // uploading turns a ring in its corner.
  import type { Snippet } from 'svelte';
  import type { AlbumPhoto } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';

  let { photos, onopen, over, wall = false, from = 0 }: { photos: AlbumPhoto[]; onopen: (p: AlbumPhoto) => void; over?: Snippet<[AlbumPhoto]>; wall?: boolean; from?: number } = $props();

  // a thumbnail fades in once it's decoded (a cached one too: its load may have fired before we listened)
  function fade(img: HTMLImageElement) {
    const on = () => img.classList.add('in');
    if (img.complete && img.naturalWidth) on(); else img.addEventListener('load', on, { once: true });
  }
</script>

<!-- div[role=button], not button: Pane's swipe from the left edge starts anywhere but on a button -->
<div class="sq" class:wall class:four={!wall && photos.length === 4} class:two={!wall && photos.length === 2} class:one={!wall && photos.length === 1}>
  {#each photos as p, i (p.key ?? p.id)}
    <div class="c" class:wait={p.pending} class:mine={p.key != null} role="button" tabindex="0" aria-label={`${t('fc.photo')} ${from + i + 1}`} aria-busy={p.pending} data-id={p.id}
      style:background-color={p.color ?? 'var(--surface-2)'} onclick={() => onopen(p)}
      onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onopen(p); } }}>
      <img src={p.thumb} alt="" loading="lazy" decoding="async" draggable="false" use:fade />
      {@render over?.(p)}
    </div>
  {/each}
</div>

<style>
  .c { position: relative; aspect-ratio: 1; overflow: hidden; content-visibility: auto; contain-intrinsic-size: auto 125px; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  .c img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; opacity: 0; transition: opacity 260ms ease-out;
    user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  .c img:global(.in) { opacity: 1; }
  .c:active img { opacity: 0.72; transition-duration: 0ms; }
  .c:focus-visible { outline: 2px solid var(--text); outline-offset: -2px; }

  /* minmax(0, 1fr): a column never widens for its content, so every cell is the same square; dense: the two small
     ones beside a large tile take the column it leaves */
  .sq { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); grid-auto-flow: dense; gap: 2px; margin: 0 calc(-1 * var(--gutter)); }
  .sq.four { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .sq.one .c, .sq.two .c { grid-column: 1 / -1; }
  .sq.two .c { aspect-ratio: 3 / 2; }
  .sq.wall { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  /* the large tiles, on a phone: only where two more photos follow to stand beside one */
  @media (max-width: 599px) {
    .sq:not(.wall, .four, .two, .one) .c:nth-child(9n + 1):not(:nth-last-child(-n + 2)) { grid-column: span 2; grid-row: span 2; }
    .sq:not(.wall, .four, .two, .one) .c:nth-child(9n + 7):not(:nth-last-child(-n + 2)) { grid-column: 2 / span 2; grid-row: span 2; }
  }
  @media (min-width: 600px) {
    .sq:not(.wall, .four, .two, .one) { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    .sq.wall { grid-template-columns: repeat(6, minmax(0, 1fr)); }
    .sq.one .c { aspect-ratio: 4 / 3; }
  }

  /* mine: it arrives (once), and while it uploads a ring turns in its corner, the photo itself at full strength */
  .mine.wait { animation: g-land 320ms var(--ease-spring) backwards; }
  @keyframes g-land { from { opacity: 0; transform: scale(0.86); } }
  .wait::before { content: ''; position: absolute; z-index: 2; top: 8px; right: 8px; width: 16px; height: 16px; border-radius: var(--r-full);
    border: 2px solid white; border-left-color: transparent; animation: g-turn 0.9s linear infinite; }
  @keyframes g-turn { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .c img { transition: none; } .mine.wait, .wait::before { animation: none; } }
</style>
