<script lang="ts">
  // Every picture (DESIGN.md §9): a ratio, the cover crop, an inset hairline, a scrim, shimmer until it loads.
  // No picture: surface-2 with the monogram.
  // `position`: the picture's focus as a CSS object-position; `lazy`: a picture below the first screen.
  // A picture that fails (offline) leaves the frame as if there were none.
  // In a Today card (HeroCard): `whole` the picture entire at its own shape, floating in the frame (a poster is never
  // cut); `frost` the picture as a backdrop, blurred and dimmed once when drawn (a filter on a still picture, never a
  // live backdrop filter); `print` the picture entire as a print lying on its card: a box of the picture's own shape
  // (the card's --shape), as large as the frame lets it; `depth` it drifts against the swipe and the page's scroll (the browser's scroll timelines).
  let { src, alt, ratio = 'wide', scrim = 'none', monogram = '', round = 'lg', position, lazy = false, whole = false, print = false, frost = false, depth = false }: {
    src?: string; alt: string; ratio?: 'hero' | 'wide' | 'compact' | 'header' | 'fill'; scrim?: 'none' | 'bottom' | 'top';
    monogram?: string; round?: 'none' | 'xs' | 'sm' | 'lg'; position?: string; lazy?: boolean; whole?: boolean; print?: boolean; frost?: boolean; depth?: boolean;
  } = $props();
  let loaded = $state(false), failed = $state<string>();
  const pic = $derived(src && failed !== src ? src : undefined);
</script>

<div class="cover ra-{ratio} r-{round}" class:whole class:print class:frost class:depth class:wait={pic && !loaded && !frost}>
  {#if pic}
    <img src={pic} {alt} class:loaded style:--pos={position || undefined} onload={() => (loaded = true)} onerror={() => (failed = src)} decoding="async" loading={lazy ? 'lazy' : undefined} />
  {:else if monogram}
    <span class="mono" aria-hidden="true">{monogram}</span>
  {/if}
  {#if scrim !== 'none'}<span class="scrim {scrim}" aria-hidden="true"></span>{/if}
</div>

<style>
  .cover { position: relative; overflow: hidden; background: var(--color-surface-2); width: 100%; }
  .cover::after { content: ''; position: absolute; inset: 0; border-radius: inherit; pointer-events: none;
    border: var(--hairline) solid var(--color-separator); }
  .ra-hero { aspect-ratio: var(--ratio-hero); }
  .ra-wide { aspect-ratio: var(--ratio-wide); }
  .ra-compact { aspect-ratio: var(--ratio-compact); }
  .ra-header { aspect-ratio: var(--ratio-header); }
  .ra-fill { height: 100%; } /* its card gives the size (HeroCard) */
  /* inside a card that rounds it: square, a hairline only where the card goes on under it */
  .r-none::after { border-width: 0 0 var(--hairline); }
  .r-xs { border-radius: var(--radius-xs); }
  .r-sm { border-radius: var(--radius-sm); }
  .r-lg { border-radius: var(--radius-lg); }
  img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; object-position: var(--pos, center); opacity: 0; transition: opacity var(--dur-fast) var(--ease-out); }
  img.loaded { opacity: 1; }
  .mono { position: absolute; inset: 0; display: grid; place-items: center; font: var(--type-title-1); color: var(--color-text-3); }
  .scrim { position: absolute; inset: 0; pointer-events: none; }
  .scrim.bottom { background: var(--scrim-cover); }
  .scrim.top { background: var(--scrim-cover-top); }
  /* a backdrop: past the frame's edges, so the blur never shows them */
  .frost { background: none; }
  .frost::after, .whole::after { content: none; }
  .frost img { inset: calc(-1 * var(--space-8)); width: calc(100% + 2 * var(--space-8)); height: calc(100% + 2 * var(--space-8)); max-width: none; filter: var(--frost-filter); }
  /* the picture entire: as tall as the frame, its own width, narrowed (its shape kept) when that is too wide; the
     nested radius, the one shadow */
  .whole { background: none; overflow: visible; }
  .whole img { inset: var(--space-3); margin: auto; width: auto; height: calc(100% - 2 * var(--space-3)); max-width: calc(100% - 2 * var(--space-3));
    object-fit: contain; border-radius: var(--radius-sm); box-shadow: var(--shadow-float); }
  .whole.wait::before { content: none; }
  /* a print: inset from the card's top and sides, centred, the nested radius, the one shadow. Its box is the picture's
     (container units; without them the picture is fitted into the room) */
  .print, .print.wait { background: none; overflow: visible; container-type: size; }
  .print::after, .print.wait::before { content: none; }
  .print img { inset: var(--space-3) var(--space-3) 0; margin: auto; width: auto; height: calc(100% - var(--space-3)); max-width: calc(100% - 2 * var(--space-3));
    object-fit: contain; border-radius: var(--radius-sm); box-shadow: var(--shadow-float); }
  @supports (width: 1cqw) {
    .print img { max-width: none; width: min(100cqw - 2 * var(--space-3), (100cqh - var(--space-3)) * var(--shape, 0.75));
      height: min((100cqw - 2 * var(--space-3)) / var(--shape, 0.75), 100cqh - var(--space-3)); }
  }
  /* a cropped picture that drifts is a little wider than its frame */
  .depth:not(.whole) img { inset: 0 calc(-1 * var(--space-4)); width: calc(100% + 2 * var(--space-4)); max-width: none; }
  @supports (animation-timeline: view()) {
    @media (prefers-reduced-motion: no-preference) {
      .depth img { animation: drift linear both, sink linear both; animation-timeline: view(inline), view(block); }
    }
  }
  @keyframes drift { from { transform: translateX(var(--space-4)); } to { transform: translateX(calc(-1 * var(--space-4))); } }
  @keyframes sink { from { translate: 0 calc(-1 * var(--space-3)); } to { translate: 0 var(--space-3); } }
  .wait { background: var(--color-fill-1); }
  .wait::before { content: ''; position: absolute; inset: 0; background: var(--shimmer-gradient); background-size: 200% 100%;
    animation: sweep var(--shimmer-dur) linear infinite; }
  @keyframes sweep { from { background-position: 100% 0; } to { background-position: -100% 0; } }
</style>
