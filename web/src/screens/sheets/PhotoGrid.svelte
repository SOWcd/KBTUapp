<script lang="ts">
  // Photos as a wall, as the phone's Photos (the Gallery and an event's album): squares edge to edge, three a row (four
  // on a wide screen); two or four photos stand two a row (no row ends in a gap), one alone wide. A tap calls `onopen`; `over` draws a
  // caller's controls on a tile (a failed upload's Retry and Remove). Mine still uploading turns a ring in its corner.
  import type { Snippet } from 'svelte';
  import type { AlbumPhoto } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';

  let { photos, onopen, over }: { photos: AlbumPhoto[]; onopen: (p: AlbumPhoto) => void; over?: Snippet<[AlbumPhoto]> } = $props();

  // a thumbnail fades in once it's decoded (a cached one too: its load may have fired before we listened)
  function fade(img: HTMLImageElement) {
    const on = () => img.classList.add('in');
    if (img.complete && img.naturalWidth) on(); else img.addEventListener('load', on, { once: true });
  }
</script>

<!-- div[role=button], not button: Pane's swipe from the left edge starts anywhere but on a button -->
<div class="sq" class:two={photos.length === 2 || photos.length === 4} class:one={photos.length === 1}>
  {#each photos as p, i (p.key ?? p.id)}
    <div class="c" class:wait={p.pending} class:mine={p.key != null} role="button" tabindex="0" aria-label={`${t('fc.photo')} ${i + 1}`} aria-busy={p.pending} data-id={p.id}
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

  /* minmax(0, 1fr): a column never widens for its content, so every cell is the same square */
  .sq { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 2px; margin: 0 calc(-1 * var(--gutter)); }
  .sq.two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .sq.one { grid-template-columns: minmax(0, 1fr); }
  @media (min-width: 600px) { .sq:not(.two, .one) { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  .sq.one .c { aspect-ratio: 4 / 3; }

  /* mine: it arrives (once), and while it uploads a ring turns in its corner, the photo itself at full strength */
  .mine.wait { animation: g-land 320ms var(--ease-spring) backwards; }
  @keyframes g-land { from { opacity: 0; transform: scale(0.86); } }
  .wait::before { content: ''; position: absolute; z-index: 2; top: 8px; right: 8px; width: 16px; height: 16px; border-radius: var(--r-full);
    border: 2px solid white; border-left-color: transparent; animation: g-turn 0.9s linear infinite; }
  @keyframes g-turn { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .c img { transition: none; } .mine.wait, .wait::before { animation: none; } }
</style>
