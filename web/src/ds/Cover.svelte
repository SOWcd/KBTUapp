<script lang="ts">
  // Every picture (DESIGN.md §9): a ratio, the cover crop, an inset hairline, a scrim, shimmer until it loads.
  // No picture: surface-2 with the monogram.
  // `position`: the picture's focus as a CSS object-position; `lazy`: a picture below the first screen.
  // A picture that fails (offline) leaves the frame as if there were none.
  let { src, alt, ratio = 'wide', scrim = 'none', monogram = '', round = 'lg', position, lazy = false }: {
    src?: string; alt: string; ratio?: 'hero' | 'wide' | 'compact' | 'header' | 'today'; scrim?: 'none' | 'bottom' | 'top' | 'today';
    monogram?: string; round?: 'none' | 'xs' | 'sm' | 'lg'; position?: string; lazy?: boolean;
  } = $props();
  let loaded = $state(false), failed = $state<string>();
  const pic = $derived(src && failed !== src ? src : undefined);
</script>

<div class="cover ra-{ratio} r-{round}" class:wait={pic && !loaded}>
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
  .ra-today { aspect-ratio: var(--ratio-today); }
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
  .scrim.today { background: var(--scrim-today); }
  .wait { background: var(--color-fill-1); }
  .wait::before { content: ''; position: absolute; inset: 0; background: var(--shimmer-gradient); background-size: 200% 100%;
    animation: sweep var(--shimmer-dur) linear infinite; }
  @keyframes sweep { from { background-position: 100% 0; } to { background-position: -100% 0; } }
</style>
