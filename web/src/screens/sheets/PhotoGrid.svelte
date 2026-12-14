<script lang="ts">
  // Photos as a wall, in the Gallery's three new looks (lib/variant.ts `gallery`); every tile's shape is known before
  // its picture loads (the photo's own width and height), so nothing moves as they arrive:
  //   square: squares edge to edge, three a row (four on a wide screen); four photos or fewer stand two a row, one alone wide
  //   rows:   every photo in its own shape, packed into rows of one height (lib/photo.ts justify), edge to edge
  //   bento:  a rounded block inside the page's gutters: a large photo with two beside it, then three in a row, the
  //           large one changing sides; what is left over at the end fills its row
  // A tap calls `onopen`; `over` draws a caller's controls on a tile (a failed upload's Retry and Remove). Mine still
  // uploading turns a ring in its corner. `first`: the first photo's number in the caller's whole list (the tiles' names).
  import type { Snippet } from 'svelte';
  import type { AlbumPhoto } from '../../lib/api';
  import { justify } from '../../lib/photo';
  import { t } from '../../lib/i18n/index.svelte';

  let { photos, look, onopen, over, first = 0 }: {
    photos: AlbumPhoto[]; look: 'square' | 'rows' | 'bento'; onopen: (p: AlbumPhoto) => void; over?: Snippet<[AlbumPhoto]>; first?: number;
  } = $props();

  const shape = (p: AlbumPhoto) => Math.min(2.4, Math.max(0.6, p.w / p.h || 1));
  const TARGET = typeof matchMedia === 'function' && matchMedia('(min-width: 600px)').matches ? 5.4 : 3.2; // a row's shapes add up to it
  const rows = $derived(look === 'rows' ? justify(photos.map(shape), TARGET).map(([a, b]) => ({ a, b, sum: photos.slice(a, b).reduce((s, p) => s + shape(p), 0) })) : []);
  // bento: threes; every other full three is the large block, its large photo on the left, then on the right
  const blocks = $derived(look === 'bento' ? Array.from({ length: Math.ceil(photos.length / 3) }, (_, k) => {
    const a = k * 3, n = Math.min(3, photos.length - a);
    return { a, n, hero: n === 3 && k % 2 === 0, flip: k % 4 === 2 };
  }) : []);

  // a thumbnail fades in once it's decoded (a cached one too: its load may have fired before we listened)
  function fade(img: HTMLImageElement) {
    const on = () => img.classList.add('in');
    if (img.complete && img.naturalWidth) on(); else img.addEventListener('load', on, { once: true });
  }
</script>

<!-- div[role=button], not button: Pane's swipe from the left edge starts anywhere but on a button -->
{#snippet tile(p: AlbumPhoto, i: number, grow?: number)}
  <div class="c" class:wait={p.pending} class:mine={p.key != null} role="button" tabindex="0" aria-label={`${t('fc.photo')} ${first + i + 1}`} aria-busy={p.pending} data-id={p.id}
    style:background-color={p.color ?? 'var(--surface-2)'} style:flex-grow={grow} onclick={() => onopen(p)}
    onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onopen(p); } }}>
    <img src={p.thumb} alt="" loading="lazy" decoding="async" draggable="false" use:fade />
    {@render over?.(p)}
  </div>
{/snippet}

{#if look === 'rows'}
  <div class="rows">
    {#each rows as r (photos[r.a].key ?? photos[r.a].id)}
      <!-- a short last row keeps the others' height: the rest of it stays empty -->
      <div class="r" style:aspect-ratio={Math.max(r.sum, TARGET * 0.7)}>
        {#each photos.slice(r.a, r.b) as p, i (p.key ?? p.id)}{@render tile(p, r.a + i, shape(p))}{/each}
        {#if r.sum < TARGET * 0.7}<i style:flex-grow={TARGET * 0.7 - r.sum}></i>{/if}
      </div>
    {/each}
  </div>
{:else if look === 'bento'}
  <div class="bento">
    {#each blocks as b (photos[b.a].key ?? photos[b.a].id)}
      <div class="b n{b.n}" class:hero={b.hero} class:flip={b.flip}>
        {#each photos.slice(b.a, b.a + b.n) as p, i (p.key ?? p.id)}{@render tile(p, b.a + i)}{/each}
      </div>
    {/each}
  </div>
{:else}
  <div class="sq" class:two={photos.length > 1 && photos.length <= 4} class:one={photos.length === 1}>
    {#each photos as p, i (p.key ?? p.id)}{@render tile(p, i)}{/each}
  </div>
{/if}

<style>
  .c { position: relative; overflow: hidden; cursor: pointer; -webkit-tap-highlight-color: transparent; }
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
  .sq .c { aspect-ratio: 1; content-visibility: auto; contain-intrinsic-size: auto 125px; }
  .sq.one .c { aspect-ratio: 4 / 3; }

  .rows { display: flex; flex-direction: column; gap: 2px; margin: 0 calc(-1 * var(--gutter)); }
  .r { display: flex; gap: 2px; content-visibility: auto; contain-intrinsic-size: auto 118px; }
  .r .c, .r i { flex: 0 1 0; min-width: 0; }

  .bento { display: flex; flex-direction: column; gap: 3px; border-radius: var(--r-l); overflow: hidden; }
  .b { display: flex; gap: 3px; aspect-ratio: 3; content-visibility: auto; contain-intrinsic-size: auto 114px; }
  .b .c { flex: 1 1 0; min-width: 0; }
  .b.n2 { aspect-ratio: 2; }
  .b.n1 { aspect-ratio: 16 / 9; }
  .b.hero { display: grid; grid-template: 1fr 1fr / 2fr 1fr; aspect-ratio: 3 / 2; }
  .b.hero .c:first-child { grid-row: 1 / span 2; }
  .b.hero.flip { grid-template-columns: 1fr 2fr; }
  .b.hero.flip .c:first-child { grid-column: 2; }
  .b.hero.flip .c:nth-child(2) { grid-area: 1 / 1; }
  .b.hero.flip .c:nth-child(3) { grid-area: 2 / 1; }

  /* mine: it arrives (once), and while it uploads a ring turns in its corner, the photo itself at full strength */
  .mine.wait { animation: g-land 320ms var(--ease-spring) backwards; }
  @keyframes g-land { from { opacity: 0; transform: scale(0.86); } }
  .wait::before { content: ''; position: absolute; z-index: 2; top: 8px; right: 8px; width: 16px; height: 16px; border-radius: var(--r-full);
    border: 2px solid white; border-left-color: transparent; animation: g-turn 0.9s linear infinite; }
  @keyframes g-turn { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .c img { transition: none; } .mine.wait, .wait::before { animation: none; } }
</style>
