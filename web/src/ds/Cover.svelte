<script lang="ts">
  // Every picture (DESIGN.md §9): a ratio, the cover crop, an inset hairline, a scrim, shimmer until it loads.
  // No picture: surface-2 with the monogram.
  let { src, alt, ratio = 'wide', scrim = 'none', monogram = '', round = 'lg' }: {
    src?: string; alt: string; ratio?: 'hero' | 'wide' | 'compact' | 'header'; scrim?: 'none' | 'bottom' | 'top';
    monogram?: string; round?: 'xs' | 'sm' | 'lg';
  } = $props();
  let loaded = $state(false);
</script>

<div class="cover ra-{ratio} r-{round}" class:wait={src && !loaded}>
  {#if src}
    <img {src} {alt} class:loaded onload={() => (loaded = true)} decoding="async" />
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
  .r-xs { border-radius: var(--radius-xs); }
  .r-sm { border-radius: var(--radius-sm); }
  .r-lg { border-radius: var(--radius-lg); }
  img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; opacity: 0; transition: opacity var(--dur-fast) var(--ease-out); }
  img.loaded { opacity: 1; }
  .mono { position: absolute; inset: 0; display: grid; place-items: center; font: var(--type-title-1); color: var(--color-text-3); }
  .scrim { position: absolute; inset: 0; pointer-events: none; }
  .scrim.bottom { background: var(--scrim-cover); }
  .scrim.top { background: var(--scrim-cover-top); }
  .wait { background: var(--color-fill-1); }
  .wait::before { content: ''; position: absolute; inset: 0; background: var(--shimmer-gradient); background-size: 200% 100%;
    animation: sweep var(--shimmer-dur) linear infinite; }
  @keyframes sweep { from { background-position: 100% 0; } to { background-position: -100% 0; } }
</style>
